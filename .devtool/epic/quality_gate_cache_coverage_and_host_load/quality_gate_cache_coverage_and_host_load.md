# Quality Gate Cache Closure, Diff Coverage Precision, and Host Load Resilience High-Level Design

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

- **Epic name**: `quality_gate_cache_coverage_and_host_load`
- **Status**: Done
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.47.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Quality Gate Cache Closure, Diff Coverage Precision, and Host Load Resilience](2026-12-18-quality-gate-cache-coverage-and-host-load-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Across polyglot Gate 4 and Pre-Review Gate runs (`v1.38`–`v1.46`), thirteen field observations (`#2077`, `#2155`, `#2174`, `#2176`, `#2219`, `#2240`, `#2241`, `#2244`, `#2416`, `#2429`, `#2440`, `#2441`, `#2442`) identified four systemic reliability defects in `quality_check`, `check_diff_coverage.py`, `_host_heavy_semaphore.py`, and the kit's `scripts/verify.sh` harness:

1. **Unsound cross-worktree cache hits, opaque runner flags, missing provenance, and hardcoded `main` defaults (`Obs 2429, 2155, 2174, 2176, 2244`)**: A capability cache hit in a fresh linked worktree reuses a prior `PASS` even when unstored compiled outputs (`target/.../bindings_wasm.wasm`, `pkg/`) are absent on disk, starving downstream coverage suites; `verify_polyglot_registry.py` lacks `--no-cache` and `--plan` (while omitting `--execute` runs the entire live gate); omitting `--base-ref` defaults to `"main"` and fails diff capabilities in `develop`-trunk repositories; `cache_hit` markers and `<base_ref>..HEAD` git-history hints are absent from compact and executive summaries; and contract validation failures hide installed `d3nexus` kit version and schema provenance.
2. **False-positive `0`-line diff coverage passes and half-up ratchet rounding (`Obs 2219, 2077`)**: `check_diff_coverage.py` reports `PASS: diff=100.0%` when zero measurable lines exist in `--source-ext` scope; `round(..., 2)` rounds stored ratchet baselines UP (`0.89026 -> 0.8903`), causing sub-1-line false regressions that stay masked when base-branch `pytest` exits before checking ratchets; and `aggregate_quality_results.py` omits per-check failure summaries.
3. **Opaque host memory-pressure blocks and misclassified low-swap-disk `SIGKILL` kills (`Obs 2240, 2440`)**: Standing macOS compressor pressure (`level 2`) blocks Gate 4 for `600s` without top-RSS culprit diagnostics while outer `D3NEXUS_HOST_MEMORY_GATE=4` overrides leak into nested `verify.sh` suites; meanwhile `com.d3nexus.oom-guard` `rule_b_critical` `SIGKILL` terminations under low free swap disk (`< 12–15 GiB`) surface as product `GATE_FAIL` (`capability_failed`) instead of infrastructure `BLOCKED` (`host_low_swap_disk`).
4. **Parallel verification stampedes and test-harness races (`Obs 2241, 2416, 2441, 2442`)**: Running single acceptance test modules outside `verify.sh` recursively spawns full `scripts/verify.sh`; `scripts/host_tuning.py:run_bench` executes without holding a host heavy slot; `test_cehm_e2e_cdp.py` and `test_vlh_host_gate_and_contract_warn_integration.py` contend inside `verify.sh`'s parallel worker pool while `test_gfhs_ar_02` enforces a brittle `elapsed < 2.0` wall-clock assertion; `FakeOllama.Handler.do_POST` flushes `Content-Length` responses before appending `fake.requests`; and `.devtool/state/` sentinel snapshots race against `quality_active.json` heartbeats.

## Goals and Non-Goals

### Goals

1. **Sound Worktree Cache `required_outputs`, Read-Only `peek`, `base_ref` Schema & Kit Provenance (`Obs 2429, 2174, 2176, 2155`)**: Add optional `required_outputs` to `CAPABILITY_CACHE_KEYS`, `_validate_capability_cache`, all 6 `*-quality.schema.json` schemas, and `_capability_cache.py` (`_output_exists` requiring files or **non-empty** directories before serving or storing cache records, plus non-mutating `peek()`), add optional top-level `base_ref` to `check-quality.schema.json` and `validate_registry()`, and surface `[kit=d3nexus@<version>, schema=<rel_path>]` provenance on non-`PASS` contract outputs.
2. **Zero-Line `NOT_APPLICABLE` Diff Coverage, Finite `Decimal` `ROUND_FLOOR` Ratchets & Executive `## Check Details` (`Obs 2219, 2077, 2244`)**: Return `NOT_APPLICABLE` (`scope_unmodified`, `diff_coverage_pct = None`, disclosing `unmeasured_source_files`) instead of `PASS 100.0%` when `0` diff lines are measured; compute percentages and `--write-package-floors` directly from integer counts / `Decimal(str(val))` with `ROUND_FLOOR` (`_to_exact_decimal` rejecting `NaN`/`Infinity` with `BlockedError`), rejecting `floor > truncate(baseline)` while allowing `floor < baseline` and formatting breach messages to `:.2f%`; and render `cache_hit` counts plus `## Check Details` in `aggregate_quality_results.py`.
3. **Top-RSS Memory-Pressure Diagnostics, Strict Two-Tier OOM-Guard `SIGKILL` Correlation, `run_bench` Heavy Slot & Harness Race Fixes (`Obs 2240, 2440, 2241, 2441, 2442`)**: Attach top-5 RSS processes and `kind="memory_pressure"` to `HostBusyError`; correlate verified `SIGKILL` (`returncode in (-9, 137)` or strict OS/compiler signal-9 crash lines — never bare `"SIGKILL"` in `rc=1` Python tracebacks) against `os.statvfs` and `~/Library/Logs/d3nexus-oom-guard.jsonl` as `BLOCKED` (`host_low_swap_disk` / `host_oom_guard_kill`); hold a host heavy slot in `scripts/host_tuning.py:run_bench`; and eliminate the `FakeOllama` (`test_local_review.py`) and `.devtool/state/` (`test_kfhm_charter_mobile_globs_integration.py`) races.
4. **Polyglot/Web Runner `resolve_default_base_ref`, `--plan`, `--no-cache`, Env Scrubbing, `NOT_APPLICABLE` Roll-Up & Failure Attribution (`Obs 2155, 2174, 2176, 2219, 2240, 2244, 2429, 2440`)**: Wire 5-step ancestor-aware `resolve_default_base_ref` (failing closed `BLOCKED` `unresolved_base_ref` on ambiguity/missing ref), `--plan`, `--no-cache`, outer `--host-memory-gate` / `--host-load-max` with child `D3NEXUS_HOST_*` scrubbing, non-cached `NOT_APPLICABLE` roll-up (`PASS`-compatible alongside `PASS` checks; `type="applicability"` evidence when all checks are `NOT_APPLICABLE`), exit-`75` and `host_low_swap_disk` `BLOCKED` propagation, `(cache_hit: <short_sha>)` compact tags, `BRANCH_HISTORY_HINT:`, and `KIT_PROVENANCE_HINT:`.
5. **`scripts/verify.sh` Timing Serialization, `--host-load-gate`, `spawns_full_suite` Guard, Docs & Section `"55"` (`Obs 2241, 2416, 2077, 2155, 2174, 2176, 2244, 2442`)**: Add `test_cehm_e2e_cdp.py` (`timeoutMs = 30000`) and `test_vlh_host_gate_and_contract_warn_integration.py` to `TIMING_SENSITIVE_SUITES`, add start-load telemetry and outer-only `--host-load-gate` (`exit 75`, bypassed when nested under `VERIFY_SH_ACTIVE=1` or `D3NEXUS_HEAVY_SLOT_HELD_DIR`), register and auto-tag `spawns_full_suite` in `tests/conftest.py` + guard `test_ohk_docs_and_acceptance.py` with a heavy slot, update 7 skill/reference docs, and register Section `"55"` cleanly isolated at the tail of `SUITES` in `scripts/verify.sh`.

### Non-Goals

- Copying compiled `target/` or multi-hundred-megabyte build directories into `<git-common-dir>/d3nexus/quality-cache/`.
- Editing any file owned concurrently by sibling `Sub-Epic C1b` (`dispatch_supervision_pool_and_full_auto_safety`, Section `"54"`): `scripts/{agy_dispatch.py, persona_config.py, dev_config.py, full_auto_mode.py, resume_context.py, token_report.py}`, `skills/dev-implementation/resources/scripts/{manage_worker_pool.py, proof_workspace.py, run_external_review.py}`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, or `tests/test_token_throttling_acceptance.py`.
- Modifying repository-local manifests in external consumer repositories inside this kit checkout.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Cache Closure, Schemas & Provenance (task_01)"]
        SCHEMA["6 *-quality.schema.json + check-quality.schema.json:<br/>required_outputs & optional top-level base_ref"]
        COMMON["_provider_manifest_common.py + validate_quality_contract.py:<br/>CAPABILITY_CACHE_KEYS & read_kit_provenance"]
        CACHE["_capability_cache.py: non-empty _output_exists,<br/>atomic _serve/_miss(required_output_missing), store & peek"]
        SCHEMA --> COMMON --> CACHE
    end

    subgraph W1B["Wave 1B: Diff Coverage, ROUND_FLOOR & Aggregation (task_02)"]
        COV["check_diff_coverage.py: 0-line NOT_APPLICABLE + unmeasured_source_files,<br/>finite _to_exact_decimal ROUND_FLOOR & --write-package-floors"]
        AGG["aggregate_quality_results.py: NOT_APPLICABLE roll-up,<br/>Providers Summary cache_hit count & ## Check Details"]
        COV --> AGG
    end

    subgraph W1C["Wave 1C: Host Pressure, OOM-Guard, Bench Slot & Harnesses (task_03)"]
        HOST["_host_heavy_semaphore.py: sample_top_rss_processes (HostBusyError.kind)<br/>& two-tier classify_host_pressure_sigkill"]
        BENCH["scripts/host_tuning.py: run_bench heavy-slot guard<br/>+ FakeOllama (#2441) & _snapshot_directory (#2442) fixes"]
    end

    subgraph W2["Wave 2: Polyglot & Web Runner Integration (task_04)"]
        VPR["verify_polyglot_registry.py + validate_web_quality.py:<br/>5-step ancestor-aware resolve_default_base_ref, --plan, --no-cache,<br/>child D3NEXUS_HOST_* scrubbing, NOT_APPLICABLE/75/OOM BLOCKED,<br/>BRANCH_HISTORY_HINT & KIT_PROVENANCE_HINT"]
    end

    subgraph W3["Wave 3: verify.sh Scheduler, Suite Guards, Docs & Section 55 (task_05)"]
        VSH["scripts/verify.sh + tests/conftest.py:<br/>TIMING_SENSITIVE_SUITES, start-load, outer --host-load-gate (exit 75),<br/>spawns_full_suite marker & isolated tail Section 55"]
        DOCS["7 skill & reference docs + test_ohk & test_cehm amendments"]
        VSH --> DOCS
    end

    CACHE --> VPR
    AGG --> VPR
    HOST --> VPR
    BENCH --> VSH
    VPR --> VSH
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| `capability_cache.<cap>.required_outputs` schema rules, non-empty directory check, read-only `peek()`, or kit version/schema provenance | `skills/quality_check/resources/scripts/_capability_cache.py`, `skills/quality_check/resources/scripts/_provider_manifest_common.py`, `skills/quality_check/resources/scripts/validate_quality_contract.py`, `skills/*-quality-check/resources/schemas/*-quality.schema.json`, `skills/quality_check/resources/schemas/check-quality.schema.json` | `tests/test_qgcch_cache_and_contract_provenance_integration.py`, `tests/test_g4t_capability_cache.py`, `skills/quality_check/resources/scripts/test_validate_quality_contract.py` |
| `0`-line diff coverage `NOT_APPLICABLE`, finite `Decimal` `ROUND_FLOOR` percentage/ratchet truncation, `--write-package-floors`, or Executive Report `## Check Details` | `skills/quality_check/resources/scripts/check_diff_coverage.py`, `skills/quality_check/resources/scripts/aggregate_quality_results.py` | `tests/test_qgcch_coverage_and_executive_report_integration.py`, `tests/test_check_diff_coverage.py`, `skills/quality_check/resources/scripts/test_aggregate_quality_results.py` |
| Memory-pressure top-RSS sampling, two-tier OOM-guard / low-swap-disk `SIGKILL` classification, or `host_tuning.py:run_bench` heavy-slot acquisition | `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `scripts/host_tuning.py` (`L412-L460`) | `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`, `tests/test_ghc_load_gate.py`, `tests/test_htr_host_tuning.py` |
| Ancestor-aware `resolve_default_base_ref`, `--plan`, `--no-cache`, child host-gate env scrubbing, `NOT_APPLICABLE` / exit-`75` / `host_low_swap_disk` propagation, or `BRANCH_HISTORY_HINT` | `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py` | `tests/test_qgcch_polyglot_runner_integration.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_ghc_runner_integration.py`, `tests/test_polyglot_gate4.py` |
| `scripts/verify.sh` `TIMING_SENSITIVE_SUITES`, `--host-load-gate`, `spawns_full_suite` auto-tagging, quality/verifier docs, or Section `"55"` | `scripts/verify.sh`, `tests/conftest.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_cehm_e2e_cdp.py`, `skills/quality_check/SKILL.md`, `skills/dev-implementation/references/gate4-semantic-integrity.md` | `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py`, `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Capability Cache `required_outputs`, Read-Only `peek`, `base_ref` Schema & Kit Provenance (`task_01`)

- **`_provider_manifest_common.py`, 6 `*-quality.schema.json`, `check-quality.schema.json` & `validate_quality_contract.py`**:
  - Extend `CAPABILITY_CACHE_KEYS` (`_provider_manifest_common.py:53-55`) to `frozenset({"closure", "artifacts", "required_outputs", "key_commands"})` and validate `required_outputs` in `_validate_capability_cache()` (`L272-L295`) as a list of non-empty safe relative paths (`is_safe_relative_path(p)` and zero `*?[` glob metacharacters).
  - Add `"required_outputs": {"type": "array", "items": {"type": "string", "minLength": 1}}` under `properties.capability_cache.additionalProperties.properties` across all 6 stack schemas (`android`, `flutter`, `ios`, `python`, `rust`, `web`).
  - Add optional top-level `"base_ref": {"type": "string", "minLength": 1, "pattern": "^[^\\s]+$"}` to `check-quality.schema.json` and `validate_quality_contract.validate_registry()` (`L68-L90`, emitting `invalid_base_ref` when empty, whitespace-containing, or non-string).
  - Add `read_kit_provenance() -> dict[str, str]` in `_provider_manifest_common.py` reading `<kit_root>/plugin.json` (`name`, `version`, `kit_root`), attach `"kit_provenance"` to non-`PASS` validator result dicts, and append ` [kit=d3nexus@<version>, schema=<schema_rel_path>]` on the header line of `format_validator_cli_output()` (`L545-L597`) whenever `status != "PASS"`.
- **`_capability_cache.py`**:
  - `_output_exists(repo_root: Path, rel_path: str) -> bool`: returns `True` iff `(repo_root / rel_path).is_file()` (returning `False` on broken symlinks) or `((repo_root / rel_path).is_dir() and any((repo_root / rel_path).iterdir()))` (returning `False` on empty directories or `OSError`).
  - `_prepare()` (`L150-L174`): checks `_has_unsafe_artifact(repo_root, _paths(entry, "required_outputs"))` -> `_miss("unsafe_artifact_path")`.
  - `_serve()` (`L214-L241`): verifies `set(required_outputs) - set(artifacts)` via `_output_exists` *before* copying any stored `artifacts` (returning `_miss("required_output_missing")` with zero writes to `repo_root`), restores `artifacts`, and verifies `all(_output_exists(repo_root, req) for req in required_outputs)`.
  - `store()` (`L318-L381`): verifies `all(_output_exists(repo_root, req) for req in _paths(entry, "required_outputs"))` before persisting a cache record, returning `{"stored": False, "reason": "required_output_missing"}` when missing or empty.
  - `peek(repo_root, provider_id, capability, entry, command, base_ref, profile, *, uses_base_ref: bool) -> dict[str, Any]`: performs read-only closure-cleanliness, closure-tree, stored-artifact, and `_output_exists` validation under shared `LOCK_SH` without copying files into `repo_root` or executing `key_commands` subprocesses (`would_hit=None, reason="key_commands_unprobed"` when `key_commands` is non-empty and deterministic prechecks pass; otherwise `{"would_hit": bool, "reason": str, "head_sha": str, "duration": float}`).

### 2. Diff Coverage `NOT_APPLICABLE`, Finite `Decimal` `ROUND_FLOOR` Ratchets & Executive Report Details (`task_02`)

- **Zero-Line `NOT_APPLICABLE` & `unmeasured_source_files` (`check_diff_coverage.py`)**:
  - Extend `collect_git_diff_lines()` (`L787-L900`) and `_collect_explicit_diff_lines()` (`L916-L992`) with `out_of_scope_out: list[str] | None = None` recording modified/untracked non-test, non-excluded source files (matching `DEFAULT_SOURCE_EXTS | _FILE_FLOOR_EXTRA_EXTS`) filtered out by `--source-ext` or `subpackage_prefix`.
  - Add `unmeasured_source_files: list[str] = field(default_factory=list)` and `not_applicable_reason: dict[str, str] | None = None` to `EvaluationResult`.
  - When `min_diff_coverage_pct is not None` and `diff_lf == 0` in `evaluate_coverage()` (`L1429-L1477`), set `diff_coverage_pct = None` (never `100.0`); when `not failures` and no workspace/package/prefix/file floors were active, set `status = "NOT_APPLICABLE"` and `not_applicable_reason = {"code": "scope_unmodified", "detail": ...}` (`main()` exits `0`), rendering `NOT_APPLICABLE: diff=n/a (0 measurable lines in scope; unmeasured_source_files=[...])` (or `PASS: ... diff=n/a (...)` when workspace/package floors were checked and passed; amending `tests/test_check_diff_coverage.py:1001-1035`).
- **Finite Exact `Decimal` `ROUND_FLOOR` Truncation & `--write-package-floors` (`LCD-1`, `check_diff_coverage.py`)**:
  - `_to_exact_decimal(value: int | float | str | Decimal, *, label: str = "coverage value") -> Decimal`: converts `bool` -> `BlockedError`, `float` -> `Decimal(str(value))` (after `math.isfinite` check), `int | str | Decimal` -> `Decimal(value)`, catching `(decimal.InvalidOperation, ValueError, TypeError)` and rejecting `not dec.is_finite()` (`NaN`, `Infinity`, `-Infinity`) with `BlockedError(f"Invalid non-finite {label}: {value!r}")` before any `.quantize(...)` call.
  - `pct_decimal_from_counts(covered: int, total: int) -> Decimal` and `truncate_pct_from_counts(covered: int, total: int, decimals: int = 2) -> float` (`ROUND_FLOOR`), plus `truncate_pct(value, decimals=2) -> float`. All measured percentages (`coverage_pct`, `diff_coverage_pct`, `file_results`, `package_results`, `enforced_coverage_pct`, `custom_floor_results`, `diff_files`) evaluate from integer counts in `Decimal` space and format floor breaches (`L1272, 1313, 1364, 1406, 1472`) at `:.2f%`.
  - `_extract_floor_pct()` / `_load_package_floors()` (`L1085-L1178`): when `"baseline"` (or integer `"covered"` + `"total"`) is present alongside `"floor"`, truncate baseline with `ROUND_FLOOR` at 2 percentage decimals (`4` ratio decimals) and raise `BlockedError` if `floor_dec > truncated_baseline_dec` while allowing `floor_dec < truncated_baseline_dec`.
  - `--write-package-floors <output_json>`: writes deterministic `ROUND_FLOOR` `0..1` 4-decimal package/prefix floor JSON directly from integer `(covered, total)` counts.
- **Executive Report Roll-Up, `cache_hit` Counts & `## Check Details` (`aggregate_quality_results.py`)**:
  - Roll up required all-`NOT_APPLICABLE` providers to `BLOCKED`, keep optional all-`NOT_APPLICABLE` providers neutral (`NOT_APPLICABLE`), and keep mixed `PASS` + `NOT_APPLICABLE` required providers `PASS`.
  - Enrich `FAIL` `decision_trace` (`L135-L143`) with failing check IDs, show `f"{chk_cnt} ({hit_cnt} cache_hit)"` in `## Providers Summary` when `hit_cnt > 0`, and render `## Check Details` (`| Provider | Check | Status | Origin / Summary |`) whenever any check is non-`PASS` or `cache_hit`.

### 3. Host Memory Top-RSS, Strict OOM-Guard `SIGKILL` Classifier, `run_bench` Heavy Slot & Harness Fixes (`task_03`)

- **Top-RSS Memory-Pressure Diagnostics (`_host_heavy_semaphore.py`)**:
  - `sample_top_rss_processes(limit: int = 5) -> list[str]` (`ps -axo pid=,rss=,comm=`, `timeout=2.0`), `HostBusyError(reason, waited_seconds, *, kind="load_ratio", top_rss=())` (`L62-L73`), and `kind="memory_pressure"` + `[top RSS: ...]` in `host_busy_reason()` / `wait_for_host_capacity()` (`L261-L327`).
- **Two-Tier OOM-Guard & Low-Swap-Disk `SIGKILL` Classifier (`LCD-2`, `_host_heavy_semaphore.py`)**:
  - `classify_host_pressure_sigkill(*, returncode, log_text, repo_root, started_epoch, finished_epoch, child_pid=None, child_pgid=None, command=(), env=None) -> dict[str, Any] | None` and `preflight_low_swap_disk(repo_root, env)`:
    - Requires `returncode in (-9, 137)` **or** line-anchored `_STRICT_SIGKILL_LINE_RE` (excluding traceback/assertion lines `E ...`, `> ...`, `assert ...`, `AssertionError ...`, `File "..."` and matching only genuine OS/Cargo/compiler signal-9 termination lines) — returning `None` immediately on ordinary `rc=1` test assertion failures even when they quote `(signal: 9, SIGKILL: kill)`.
    - Correlates against `os.statvfs(repo_root)` and trailing `64 KiB` of `D3NEXUS_OOM_GUARD_LOG` / `~/Library/Logs/d3nexus-oom-guard.jsonl` within `[started_epoch - 5.0, finished_epoch + 5.0]` strictly by **positive victim or repository identity** (`child_pid`/`child_pgid` in `{pid, ppid, pgid, *killed_pids}` or `str(repo_root)` / `str(repo_root.resolve())` in `rec["command"]` — never by time-window or generic executable token alone), returning `host_low_swap_disk` on positively correlated Rule B kills recorded with `swap_free_gb < 8.0` or auditless `free_gib < 5.0` under current memory pressure (`memorystatus_level <= 25` or reclaimable RAM `< 15%`), and `host_oom_guard_kill` on every other positively correlated kill (amended 2026-12-18 to the Rule B limits of `scripts/macos_oom_guard.py`; swap in use is reported but never a condition).
- **Benchmark Heavy Slot & Test-Harness Race Amendments**:
  - `scripts/host_tuning.py:run_bench` (`L412-L460` only): acquires `with acquire_heavy_capability_slot(...) as slot_idx:` (`provider_id="host_tuning"`, `capability="bench"`, writing JSON metadata into `heavy_quality_slot_<slot_idx>.lock`) and passes `D3NEXUS_HEAVY_SLOT_HELD_DIR` to `runner(...)` children when `slot_idx is not None`.
  - `skills/dev-implementation/resources/scripts/test_local_review.py` (`L62-L84`, `(amend)`): appends to `fake.requests` *before* `self.reply(...)` in non-streaming `do_POST` branches and immediately after `self.stream(...)` in streaming mode.
  - `tests/test_kfhm_charter_mobile_globs_integration.py` (`L171-L183`, `(amend)`): excludes `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` (ignoring transient `FileNotFoundError`) in `_snapshot_directory`.
  - `tests/test_ghc_load_gate.py` (`L102-L125`, `(amend)`): preserves exact `caught.value.reason == expected` on `load_ratio` while allowing the ` [top RSS: ...]` suffix (`startswith(expected)` or deterministic `sample_top_rss_processes` stub) on `memory_pressure` cases in `test_ghc_ec_01_busy_for_whole_budget_raises`.

### 4. Polyglot & Web Runner Integration (`task_04`)

- **5-Step Ancestor-Aware `resolve_default_base_ref` (`LCD-3`, `verify_polyglot_registry.py`)**:
  - Resolves `--base-ref` -> `check_quality.json` `base_ref` -> `.agents/contract_map.json` `base_ref` (`try/except (OSError, UnicodeError, json.JSONDecodeError)`) -> `refs/remotes/origin/HEAD` (`origin/<branch>` when local `<branch>` is a strict ancestor via `git merge-base --is-ancestor`, else `<branch>`) -> single local trunk (`refs/heads/develop` or `refs/heads/main`), or with both present the one whose merge base with `HEAD` is nearer (amended 2026-12-18; still ambiguous when a trunk already contains `HEAD` or neither merge base descends from the other); verifies `<ref>^{commit}` and fails closed with `BLOCKED` (`unresolved_base_ref` + `kit_provenance`) before running any capability. `--rebind-if-code-unchanged` prefers `receipt.get("base_ref")` before `resolve_default_base_ref`.
- **`--plan`, `--no-cache`, Outer Host Flags, `NOT_APPLICABLE` / `75` / OOM `BLOCKED` & Attribution Hints (`verify_polyglot_registry.py`, `validate_web_quality.py`, `test_gfhs_fast_path_and_runner.py` `(amend)`)**:
  - `--plan` (`_capability_cache.peek`, mutually exclusive with `--results` / `--mark-gate4-complete` / `--rebind-if-code-unchanged`), explicit `--execute` help text, and `--no-cache` (`use_cache: bool = True`, bypassing `lookup` while refreshing `store` on clean live `PASS`).
  - `--host-memory-gate {0,2,4}` and `--host-load-max <float>` on outer CLI, scrubbing `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and `D3NEXUS_HOST_LOAD_WAIT` in `_build_capability_env()` (and `validate_web_quality.py`), plus 1-run Role 1.0 escalation text on `HostBusyError.kind == "memory_pressure"`.
  - Non-cached `NOT_APPLICABLE` parsing (`GATE_NOT_APPLICABLE:` compact output, mixed `PASS` + `NOT_APPLICABLE` -> provider `PASS` + `gate4_receipt.json`, all-`NOT_APPLICABLE` -> provider `NOT_APPLICABLE` + `type="applicability"` evidence), exit `75` -> `BLOCKED` (`host_busy`), `classify_host_pressure_sigkill` -> `BLOCKED` (`host_low_swap_disk` / `host_oom_guard_kill`), `(cache_hit: <short_sha>)` on cached `GATE_PASS:`, `BRANCH_HISTORY_HINT:` / `FAILURE_ATTRIBUTION_RULE:`, and `KIT_PROVENANCE_HINT:`.
  - `tests/test_gfhs_fast_path_and_runner.py` (`L218-L233, L1164-L1168`, `(amend)`): defaults `D3NEXUS_HOST_LOAD_MAX="0"` and `D3NEXUS_HOST_MEMORY_GATE="0"` in `_run_vpr_cli` and replaces `elapsed < 2.0` with structural re-entrancy assertions + `elapsed < 30.0`.

### 5. `scripts/verify.sh` Scheduler, `spawns_full_suite` Marker, Docs & Section `"55"` (`task_05`)

- **`scripts/verify.sh` & `tests/test_cehm_e2e_cdp.py` `(amend)`**:
  - Captures `INHERITED_VERIFY_SH_ACTIVE="${VERIFY_SH_ACTIVE:-}"` before `export VERIFY_SH_ACTIVE=1`, scrubs `D3NEXUS_HOST_*` (unless `D3NEXUS_VERIFY_KEEP_HOST_GATE=1`), adds `tests/test_cehm_e2e_cdp.py` (`waitFor` `timeoutMs = 30000` at `L403`) and `tests/test_vlh_host_gate_and_contract_warn_integration.py` to `TIMING_SENSITIVE_SUITES`, logs `(start load <load1:.2f>/<cpus>)` in the suite summary, implements outer-only `--host-load-gate` (`exit 75` `BLOCKED: host_busy` without caching, bypassed when `INHERITED_VERIFY_SH_ACTIVE == "1"` or `D3NEXUS_HEAVY_SLOT_HELD_DIR` is non-empty and unsetting `D3NEXUS_VERIFY_HOST_LOAD_*`), and appends **Section `"55"`** isolated cleanly at the tail of `SUITES` for `"54"` -> `"55"` -> `"56"` Stage 4 merge ordering.
- **`tests/conftest.py` `(amend)` & `tests/test_ohk_docs_and_acceptance.py` `(amend)`**:
  - Registers `spawns_full_suite` and auto-tags `FULL_SUITE_SPAWNING_TESTS` (`tests/test_ohk_docs_and_acceptance.py`, `tests/test_token_throttling_acceptance.py`) in `pytest_collection_modifyitems`; wraps live `verify_sh_full_result()` in `acquire_heavy_capability_slot`.
- **Skill & Reference Docs**:
  - Updates `skills/quality_check/SKILL.md`, `skills/quality_check/references/gate4-speed-guide.md`, `skills/quality_check/references/executive-report-format.md`, `skills/python-quality-check/SKILL.md`, `skills/dev-implementation/references/gate4-semantic-integrity.md`, `skills/dev-designer/references/design-risk-sections.md`, and `skills/dispatching-parallel-agents/SKILL.md`.

## Least-Confident Decisions

### LCD-1: Finite zero-binary-float `Decimal` `ROUND_FLOOR` conversion and `floor <= truncate(baseline)` ratchet ceiling validation in `check_diff_coverage.py`

- **Assumption**: Converting floats via `Decimal(str(value))` inside `_to_exact_decimal()` (rejecting `NaN`/`Infinity` with `BlockedError` before `.quantize(...)`), computing all measured coverage percentages directly from integer `(covered, total)` counts in `Decimal` space with `ROUND_FLOOR` (`0.01%`), and rejecting `floor > truncate(baseline)` only when `"baseline"` (or `"covered"`/`"total"`) metadata is present eliminates IEEE-754 binary float drift (`0.29 * 100 -> 28.999999999999996`) and upward ratchet rounding without breaking existing `package_floors.json` files or pre-existing `tests/test_check_diff_coverage.py` threshold expectations.
- **If wrong**: Either a pre-existing `test_check_diff_coverage.py` fixture asserts a half-up rounded `.xx` percentage on a repeating fraction or passes a malformed non-finite baseline string expecting a different exception class. Grounded against `tests/test_check_diff_coverage.py` (`L204, 389, 500, 779, 812` — `5/6 = 83.33` already matches `ROUND_FLOOR`) and verified across `0.29`, `0.57`, `1761/1978`, and `NaN`/`Infinity` inputs in `task_02`.
- **Tasks**: `task_02_diff_coverage_not_applicable_and_ratchet_truncation.md`

### LCD-2: Two-tier `SIGKILL` detection (`returncode in (-9, 137)` vs line-anchored `_STRICT_SIGKILL_LINE_RE`) and positive PID/repo-path OOM-guard audit correlation

- **Assumption**: Restricting log-based `SIGKILL` detection when `returncode not in (-9, 137)` strictly to line-anchored OS/compiler/runner signal-9 termination lines (`_STRICT_SIGKILL_LINE_RE`, explicitly rejecting Python assertion/traceback lines such as `E AssertionError: expected (signal: 9, SIGKILL: kill)`), requiring positive `child_pid`/`child_pgid` or `str(repo_root)` identity on `d3nexus-oom-guard.jsonl` matches (never time-window-only or generic command tokens), and gating the auditless low-disk fallback (`free_gib < 5.0` under current memory pressure) on verified signal-9 termination accurately classifies Cargo/pytest OOM-guard kills as `BLOCKED` (`host_low_swap_disk`) without converting product assertion failures or unrelated concurrent kills into `BLOCKED`.
- **If wrong**: A language wrapper formats a child `SIGKILL` crash line outside `_STRICT_SIGKILL_LINE_RE` while returning a non-137 wrapper exit code, or an OOM-guard kill of a grandchild process occurs whose PGID differs from `child_pgid` and whose truncated `command` omits `repo_root`. `_STRICT_SIGKILL_LINE_RE` covers POSIX/BSD/Cargo/LLVM/Xcode signal-9 termination lines, `verify_polyglot_registry.py` spawns capability subprocesses in their own process group (`child_pgid == child_pid`) matching `macos_oom_guard.py`'s `pgid` / `killed_pids` fields, and `task_03` tests quoted-signature `AssertionError` tracebacks, concurrent unrelated-victim `rule_b_critical` entries, and Cargo `exit 101` signal-9 kills.
- **Tasks**: `task_03_host_pressure_oom_guard_and_bench_slot.md`

### LCD-3: 5-step ancestor-aware `resolve_default_base_ref` and non-cached `NOT_APPLICABLE` provider roll-up in `verify_polyglot_registry.py`

- **Assumption**: Resolving omitted `--base-ref` via `--base-ref` -> `check_quality.json` `base_ref` -> fault-tolerant `contract_map.json` `base_ref` -> `refs/remotes/origin/HEAD` (selecting `origin/<branch>` when local `<branch>` is a strict ancestor, else `<branch>`) -> single local trunk, or the nearer fork point of `develop` and `main`, preserves all `20+` existing `git init -b main` hermetic test suites while avoiding stale local trunks in linked-worktree `develop` repositories and failing closed (`BLOCKED` `unresolved_base_ref`) when history cannot separate the two branches; and rolling up mixed `PASS` + `NOT_APPLICABLE` checks to provider `PASS` (without calling `_capability_cache.store()` on `NOT_APPLICABLE`) keeps `gate4_receipt.json` and `validate_provider_result` valid.
- **If wrong**: An existing runner test invokes `verify_polyglot_registry.py` in a non-git directory or a repo with both `main` and `develop` without `--base-ref`, or `validate_provider_result` rejects an all-`NOT_APPLICABLE` provider lacking `type="applicability"` evidence. Non-git directory contract checks remain untouched, all-`NOT_APPLICABLE` providers attach `type="applicability"` evidence automatically, and `task_04` runs `test_gfhs_fast_path_and_runner.py`, `test_ghc_runner_integration.py`, `test_polyglot_gate4.py`, and `test_g4t_capability_cache.py` in `REGRESSION`.
- **Tasks**: `task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md`

## Impact Analysis

### Semantic Touchpoint Matrix

| Capability | Target Module & Anchor | Owner Task | `Blocked by` | Existing Callers / Suites to Keep Green |
|---|---|---|---|---|
| `required_outputs` cache closure, non-empty `_output_exists`, read-only `peek`, `base_ref` schema & `kit_provenance` (`Obs 2429, 2174, 2176, 2155`) | `skills/quality_check/resources/scripts/_capability_cache.py` (`L150-L245`, `L318-L381`), `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`L53-L55`, `L272-L295`, `L545-L597`), `skills/quality_check/resources/scripts/validate_quality_contract.py` (`L68-L90`), 6 `*-quality.schema.json`, `check-quality.schema.json`, `tests/test_g4t_capability_cache.py` `(amend)` (`L686-L690`) | `task_01` | None (Wave 1) | `tests/test_g4t_capability_cache.py`, `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `skills/quality_check/resources/scripts/test_quality_provider_acceptance.py` |
| `0`-line diff `NOT_APPLICABLE`, finite `Decimal` `ROUND_FLOOR` ratchets, `--write-package-floors` & Executive `## Check Details` (`Obs 2219, 2077, 2244`) | `skills/quality_check/resources/scripts/check_diff_coverage.py` (`L182-L195`, `L787-L992`, `L1085-L1178`, `L1250-L1535`), `skills/quality_check/resources/scripts/aggregate_quality_results.py` (`L40-L60`, `L100-L243`), `tests/test_check_diff_coverage.py` `(amend)` (`L1001-L1035`) | `task_02` | None (Wave 1) | `tests/test_check_diff_coverage.py`, `skills/quality_check/resources/scripts/test_aggregate_quality_results.py` |
| Top-RSS `HostBusyError`, two-tier OOM-guard `SIGKILL` classifier, `run_bench` heavy slot & `FakeOllama` / sentinel race fixes (`Obs 2240, 2440, 2241, 2441, 2442`) | `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`L62-L73`, `L261-L327`), `scripts/host_tuning.py` (`run_bench` `L412-L460` only), `skills/dev-implementation/resources/scripts/test_local_review.py` `(amend)` (`L62-L84`), `tests/test_kfhm_charter_mobile_globs_integration.py` `(amend)` (`L171-L183`), `tests/test_ghc_load_gate.py` `(amend)` (`L102-L125`) | `task_03` | None (Wave 1) | `tests/test_ghc_load_gate.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_htr_host_tuning.py`, `skills/dev-implementation/resources/scripts/test_local_review.py`, `tests/test_kfhm_charter_mobile_globs_integration.py` |
| `resolve_default_base_ref`, `--plan`, `--no-cache`, child `D3NEXUS_HOST_*` scrubbing, `NOT_APPLICABLE`/`75`/OOM `BLOCKED` & attribution hints (`Obs 2155, 2174, 2176, 2219, 2240, 2244, 2429, 2440`) | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L1745-L2020`, `L2780-L3076`), `skills/web-quality-check/resources/scripts/validate_web_quality.py` (`L650-L980`), `tests/test_gfhs_fast_path_and_runner.py` `(amend)` (`L218-L233`, `L1164-L1168`) | `task_04` | `task_01`, `task_02`, `task_03` (Wave 2) | `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_ghc_runner_integration.py`, `tests/test_polyglot_gate4.py`, `tests/test_g4t_capability_cache.py` |
| `verify.sh` `TIMING_SENSITIVE_SUITES`, start-load, outer `--host-load-gate`, `spawns_full_suite`, docs & isolated tail Section `"55"` (`Obs 2241, 2416, 2077, 2155, 2174, 2176, 2244, 2442`) | `scripts/verify.sh` (`L1-L40`, `L760-L863`), `tests/conftest.py` `(amend)` (`L1-L33`), `tests/test_ohk_docs_and_acceptance.py` `(amend)` (`L350-L362`, `L405`, `L423`), `tests/test_cehm_e2e_cdp.py` `(amend)` (`L403`), 7 skill/reference `.md` docs | `task_05` | `task_01`, `task_02`, `task_03`, `task_04` (Wave 3) | `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`, `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` |

Charter & pinned-literal check (`Check 1`): `scripts/verify.sh` (`task_05`) matches `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` (`task_05`) matches `behaviour_doc_paths`; all five tasks carry `review_tier: "full"`. All nine pre-existing test amendments across `task_01`..`task_05` (including `[SE-02]` on `tests/test_g4t_capability_cache.py:686-690` and `[SE-03]` on `tests/test_ghc_load_gate.py:102-125`) are declared explicitly with `(amend)`, and zero files owned by concurrent `Sub-Epic C1b` are touched.

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory or symlink, and all JSON schema additions (`capability_cache.<cap>.required_outputs` and optional top-level `base_ref`), CLI flags (`--plan`, `--no-cache`, `--host-memory-gate`, `--host-load-max`, `--write-package-floors`, `verify.sh --host-load-gate`), and report sections (`## Check Details`) are additive backward-compatible v1 extensions.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/quality-gate-cache-coverage-and-host-load.xml tests/test_qgcch_cache_and_contract_provenance_integration.py tests/test_qgcch_coverage_and_executive_report_integration.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py tests/test_qgcch_polyglot_runner_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py -> build/test-results/quality-gate-cache-coverage-and-host-load.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Linked-worktree `required_outputs` cache closure, `peek()`, `base_ref` schema & `kit_provenance` | `_capability_cache.py`, `_provider_manifest_common.py`, 6 `*-quality.schema.json`, `check-quality.schema.json` | `validate_<stack>_quality.py`, `validate_quality_contract.py`, `verify_polyglot_registry.py` | Tier C1 multi-worktree temp git repos & all 6 stack validator CLIs |
| `0`-line diff `NOT_APPLICABLE`, finite `Decimal` `ROUND_FLOOR` ratchets & `## Check Details` | `check_diff_coverage.py`, `aggregate_quality_results.py` | `verify_polyglot_registry.py`, `validate_web_quality.py`, Gate 4 Executive Reports | Tier C1 LCOV/Cobertura multi-language git-diff fixtures & precision boundary suites |
| Top-RSS `HostBusyError`, two-tier OOM-guard `SIGKILL` correlation & `run_bench` heavy slot | `_host_heavy_semaphore.py`, `scripts/host_tuning.py` | `verify_polyglot_registry.py`, `validate_web_quality.py`, `host_tuning.py` CLI | Tier C1 simulated `d3nexus-oom-guard.jsonl` + `statvfs` + `flock` contention fixtures |
| Ancestor-aware `resolve_default_base_ref`, `--plan`, `--no-cache`, env scrubbing & `BRANCH_HISTORY_HINT` | `verify_polyglot_registry.py`, `validate_web_quality.py` | `@quality_check` Gate 4 / `pr` runs, `gate4_receipt.json` consumers | Tier C1 multi-branch (`origin/develop` vs local `develop`) polyglot/web runner subprocesses |
| `verify.sh` `TIMING_SENSITIVE_SUITES`, `--host-load-gate`, `spawns_full_suite` & Section `"55"` | `scripts/verify.sh`, `tests/conftest.py`, skill/reference docs | Kit CI, parallel agent workers, Gate 4 verifiers | Tier C1 synthetic `verify.sh` invocations, `pytest --collect-only -m`, & `--static-only` |

## Verification Environment

- **Data Isolation**: Every test creates temporary git repositories, linked git worktrees, capability caches, simulated `d3nexus-oom-guard.jsonl` logs, and lock directories strictly inside pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, `D3NEXUS_HOST_LOAD_MAX=0`, and `D3NEXUS_HOST_MEMORY_GATE=0` unless explicitly testing host-gate overrides.
- **Zero External Network or Live Daemon Dependencies**: All five tasks exercise Python 3 stdlib and POSIX shell scripts locally with zero network calls or live `launchd` mutations.
- **Forbidden Live Stores**: This checkout's live `.devtool/state/` (except ambient read-only telemetry heartbeat files `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, `.tmp-*` written by outer quality gates, which sentinel snapshots must exclude per `#2442`), `.devtool/GATE_LEDGER.md`, `.worktrees/`, `.vscode/settings.json`, and `~/Library/Logs/d3nexus-oom-guard.jsonl`. No task requires any external `Needs` environment variable.
- **Live-store sentinel**: `task_01` (`tests/test_qgcch_cache_and_contract_provenance_integration.py::test_qgcch_hp_01_linked_worktree_required_outputs_and_live_store_sentinel`) snapshots the checkout's `.devtool/state/` (excluding transient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, `.tmp-*`) before and after multi-worktree cache operations to prove zero writes escape `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 25 scenarios (`QGCCH-HP-01`..`QGCCH-HP-07`, `QGCCH-EC-01`..`QGCCH-EC-06`, `QGCCH-ST-01`..`QGCCH-ST-04`, `QGCCH-AR-01`..`QGCCH-AR-04`, `QGCCH-FR-01`..`QGCCH-FR-04`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Three-Wave Conflict-Free Execution DAG (`0` Concurrent `Allowed files` Overlaps)**:
  - **Wave 1 (Parallel across 3 file-disjoint tasks)**:
    - `task_01`: `_capability_cache.py`, `_provider_manifest_common.py`, 6 `*-quality.schema.json`, `check-quality.schema.json`, `validate_quality_contract.py`, `tests/test_g4t_capability_cache.py` `(amend)`.
    - `task_02`: `check_diff_coverage.py`, `aggregate_quality_results.py`, `tests/test_check_diff_coverage.py` `(amend)`.
    - `task_03`: `_host_heavy_semaphore.py`, `scripts/host_tuning.py` (`run_bench` `L412-L460` only), `skills/dev-implementation/resources/scripts/test_local_review.py` `(amend)`, `tests/test_kfhm_charter_mobile_globs_integration.py` `(amend)`, `tests/test_ghc_load_gate.py` `(amend)`.
  - **Wave 2 (Blocked by `task_01`, `task_02`, `task_03`)**:
    - `task_04`: `verify_polyglot_registry.py`, `validate_web_quality.py`, `tests/test_gfhs_fast_path_and_runner.py` `(amend)`.
  - **Wave 3 (Final Level-2 Tier C & Load-Bearing Wiring — Blocked by `task_01`..`task_04`)**:
    - `task_05`: `scripts/verify.sh` (Section `"55"` isolated at `SUITES` tail), `tests/conftest.py` `(amend)`, `tests/test_ohk_docs_and_acceptance.py` `(amend)`, `tests/test_cehm_e2e_cdp.py` `(amend)`, and 7 skill/reference markdown documents.
- **Stage 4 Ordered Tail Rebase Note (`"54"` -> `"55"` -> `"56"`)**: Keep Section `"55"` cleanly isolated at the tail of `SUITES` in `scripts/verify.sh` so Stage 4 integration alongside concurrent sibling epics (`Sub-Epic C1b` Section `"54"` and any Section `"56"` sibling) preserves ascending numerical section order (`"54"` -> `"55"` -> `"56"`).
- **Rollback Plan**: All schema, cache, CLI, and report changes are additive and stdlib-only; reverting the epic merge commit restores prior gate behaviour cleanly without cache or state migration.
- **Post-Merge Observation Closure**: Upon Stage 4 local merge into `main`, close Observations `2077, 2155, 2174, 2176, 2219, 2240, 2241, 2244, 2416, 2429, 2440, 2441, 2442` via `./bin/d3nexus obs-close`.

## Kanban Tasks Breakdown

1. [Task 01](task_01_capability_cache_required_outputs_and_schemas.md) — Add `required_outputs` to `CAPABILITY_CACHE_KEYS`, all 6 `*-quality.schema.json` schemas, and `_capability_cache.py` (`_output_exists` non-empty directory check, zero-partial-write `_serve`, `store`, and read-only `peek`), amend `tests/test_g4t_capability_cache.py:686-690`, add optional `base_ref` to `check-quality.schema.json` and `validate_registry()`, and surface `kit_provenance` on non-`PASS` contract outputs (`Obs 2429, 2174, 2176, 2155`) (`QGCCH-HP-01`, `QGCCH-HP-02`, `QGCCH-EC-01`, `QGCCH-AR-01`, `QGCCH-FR-01`; `review_tier: "full"`).
2. [Task 02](task_02_diff_coverage_not_applicable_and_ratchet_truncation.md) — Return `NOT_APPLICABLE` (`scope_unmodified`, `unmeasured_source_files`) on `0`-line diff coverage, enforce finite exact `Decimal` `ROUND_FLOOR` truncation + `floor <= truncate(baseline)` ceiling validation + `--write-package-floors` in `check_diff_coverage.py`, amend `tests/test_check_diff_coverage.py:1001-1035`, and add `NOT_APPLICABLE` roll-up, `cache_hit` counts, and `## Check Details` in `aggregate_quality_results.py` (`Obs 2219, 2077, 2244`) (`QGCCH-HP-03`, `QGCCH-EC-02`, `QGCCH-EC-03`, `QGCCH-ST-01`, `QGCCH-FR-02`; `LCD-1`; `review_tier: "full"`).
3. [Task 03](task_03_host_pressure_oom_guard_and_bench_slot.md) — Add `sample_top_rss_processes()` (`HostBusyError.kind="memory_pressure"`) and strict two-tier `classify_host_pressure_sigkill()` (`host_low_swap_disk` / `host_oom_guard_kill`) in `_host_heavy_semaphore.py`, acquire a host heavy slot in `scripts/host_tuning.py:run_bench` (`L412-L460`), amend `tests/test_ghc_load_gate.py:102-125`, and fix the `FakeOllama` (`test_local_review.py`) and `.devtool/state/` sentinel (`test_kfhm_charter_mobile_globs_integration.py`) races (`Obs 2240, 2440, 2241, 2441, 2442`) (`QGCCH-HP-04`, `QGCCH-EC-04`, `QGCCH-ST-02`, `QGCCH-AR-02`, `QGCCH-FR-03`; `LCD-2`; `review_tier: "full"`).
4. [Task 04](task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md) — Wire 5-step ancestor-aware `resolve_default_base_ref()`, `--plan`, `--no-cache`, outer `--host-memory-gate` / `--host-load-max` with child `D3NEXUS_HOST_*` scrubbing, non-cached `NOT_APPLICABLE` + exit-`75` + `host_low_swap_disk` handling, `(cache_hit: <short_sha>)` compact tags, `BRANCH_HISTORY_HINT:`, and `KIT_PROVENANCE_HINT:` across `verify_polyglot_registry.py` and `validate_web_quality.py`, plus amend `tests/test_gfhs_fast_path_and_runner.py` (`Obs 2155, 2174, 2176, 2219, 2240, 2244, 2429, 2440`) (`QGCCH-HP-05`, `QGCCH-HP-06`, `QGCCH-EC-05`, `QGCCH-ST-03`, `QGCCH-FR-04`; `LCD-3`; `review_tier: "full"`).
5. [Task 05](task_05_verify_sh_scheduling_suite_guards_docs_and_section55.md) — Expand `TIMING_SENSITIVE_SUITES`, log `start load`, add outer-only `--host-load-gate` (`exit 75`), register `spawns_full_suite` in `tests/conftest.py` + guard `test_ohk_docs_and_acceptance.py` and `test_cehm_e2e_cdp.py`, update 7 skill/reference docs, and register Section `"55"` isolated at the tail of `SUITES` in `scripts/verify.sh` (`Obs 2241, 2416, 2077, 2155, 2174, 2176, 2244, 2442`) (`QGCCH-HP-07`, `QGCCH-EC-06`, `QGCCH-ST-04`, `QGCCH-AR-03`, `QGCCH-AR-04`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Component Design §2.2 & Risks (`Gate 1 Carry-Forward Guardrails`)**: Incorporated directly into both the approved Stage 1 spec and this HLD (non-AC-changing hardening): (1) `_to_exact_decimal()` in `check_diff_coverage.py` (`task_02`) explicitly catches `(decimal.InvalidOperation, ValueError, TypeError)` and rejects non-finite `Decimal` values (`not dec.is_finite()`, e.g., `NaN` / `Infinity` in malformed `--package-floors` inputs) with `BlockedError` before calling `.quantize(...)`; and (2) Section `"55"` in `scripts/verify.sh` (`task_05`) is isolated cleanly at the tail of `SUITES` to preserve ascending section order (`"54"` -> `"55"` -> `"56"`) during Stage 4 rebases alongside concurrent sibling epics.
- **[SE-02] Pinned Existing-Test Audit & Task 01 Contract Amendment (`tests/test_g4t_capability_cache.py:686-690`)**: Pre-flight audit of `task_01_capability_cache_required_outputs_and_schemas` identified that `test_g4t_ec_10_malformed_capability_cache_is_rejected_by_every_validator` (`tests/test_g4t_capability_cache.py:686-690`) asserts `set(entry_schema["properties"]) == {"closure", "artifacts", "key_commands"}` across all 6 `*-quality.schema.json` schemas. Authorized `tests/test_g4t_capability_cache.py` `(amend)` in `task_01` (`QGCCH-AR-01`) to add `"required_outputs"` to that expected property set while preserving all other assertions in `tests/test_g4t_capability_cache.py`.
- **[SE-03] Pinned Existing-Test Audit & Task 03 Contract Amendment (`tests/test_ghc_load_gate.py:102-125`)**: Pre-flight audit of `task_03_host_pressure_oom_guard_and_bench_slot` identified that `test_ghc_ec_01_busy_for_whole_budget_raises` (`tests/test_ghc_load_gate.py:102-125`) asserts exact string equality `caught.value.reason == expected` across both `load_ratio` and `memory_pressure` cases, whereas `wait_for_host_capacity()` now appends ` [top RSS: ...]` on memory-pressure `HostBusyError` (`QGCCH-HP-04`). Authorized `tests/test_ghc_load_gate.py` `(amend)` in `task_03` (`QGCCH-HP-04`) to allow the ` [top RSS: ...]` suffix (`startswith(expected)` on memory-pressure cases or a deterministic `sample_top_rss_processes` stub) while preserving exact `reason == expected` equality on `load_ratio` and all other assertions in `tests/test_ghc_load_gate.py`.

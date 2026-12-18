# Quality Gate Cache Closure, Diff Coverage Precision, and Host Load Resilience

- **Status**: Draft (Awaiting Gate 1 Review)
- **Date**: 2026-12-18
- **PIC**: trananh
- **Change kind**: feature
- **Target Epic**: `quality_gate_cache_coverage_and_host_load`
- **Design model**: `gemini-4-carbon-high` (Role 2.1 AI Architect & Reviewer)
- **Tracked Observations**: `#2077`, `#2155`, `#2174`, `#2176`, `#2219`, `#2240`, `#2241`, `#2244`, `#2416`, `#2429`, `#2440`, `#2441`, `#2442`

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Problem Statement and Goals](#problem-statement-and-goals)
- [Approaches Considered and Design Decisions](#approaches-considered-and-design-decisions)
- [Structural Inventory](#structural-inventory)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Component Design](#component-design)
- [Concurrency, Safety Bounds, and Pinned Existing-Test Audit](#concurrency-safety-bounds-and-pinned-existing-test-audit)
- [Verification Strategy](#verification-strategy)
- [Risks and Dependencies](#risks-and-dependencies)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| Capability cache hits in fresh linked worktrees skip build-producing capabilities (`rust-core:wasm`) when unstored side-effect binaries are absent (`#2429`) | `skills/quality_check/resources/scripts/_provider_manifest_common.py:53-55,272-295` restricts `CAPABILITY_CACHE_KEYS` to `{"closure", "artifacts", "key_commands"}` across all 6 `skills/*-quality-check/resources/schemas/*-quality.schema.json` schemas (`additionalProperties: false`). `skills/quality_check/resources/scripts/_capability_cache.py:214-241` (`_serve`) checks and restores only `artifacts` copied into `<git-common-dir>/d3nexus/quality-cache/`, has no `required_outputs` worktree presence check, `verify_polyglot_registry.py:2923-2981` has no `--no-cache` flag, and `aggregate_quality_results.py:195-206` (`render_executive_report`) omits `cache_hit` visibility. | Add optional `required_outputs` to `CAPABILITY_CACHE_KEYS`, `_validate_capability_cache`, and all 6 `*-quality.schema.json` schemas; return `_miss("required_output_missing")` in `_capability_cache._serve` (and refuse `store` with `"required_output_missing"`) when any declared output is missing in `repo_root`; add `--no-cache` to `verify_polyglot_registry.py` and `validate_web_quality.py`; and surface `cache_hit` in `format_compact_output` and `render_executive_report`. |
| `verify_polyglot_registry.py` hardcodes `--base-ref` fallback to `"main"` and fails diff capabilities in `develop`-based repositories (`#2155`) | `skills/quality_check/resources/scripts/verify_polyglot_registry.py:2939,2996,3007` falls back to `"main"` whenever `--base-ref` is omitted, and `skills/quality_check/resources/schemas/check-quality.schema.json:10-101` plus `validate_quality_contract.py:77-84` reject `"base_ref"` in `check_quality.json`. Meanwhile, `20+` existing `tmp_path` test suites (`test_g4t_capability_cache.py:242`, `test_ghc_runner_integration.py:150`, `test_polyglot_gate4.py:228`) invoke `verify_polyglot_registry.py` without `--base-ref` in local-only `git init -b main` fixtures with no `origin/HEAD`. | Add optional top-level `"base_ref"` to `check-quality.schema.json` and `validate_registry`; auto-derive `base_ref` in priority order (`--base-ref` -> `check_quality.json` `base_ref` -> `.agents/contract_map.json` `base_ref` -> `refs/remotes/origin/HEAD` -> unambiguous single local trunk `develop` XOR `main`); verify `git rev-parse --verify --quiet <ref>^{commit}` and return `BLOCKED` (`unresolved_base_ref`) before running any capability when ambiguous or unresolvable; and include `--base-ref "<base_ref>"` in `skills/quality_check/SKILL.md`. |
| Omitting `--execute` runs the full live gate silently, with no `--plan` dry-run inspection mode (`#2174`) | `skills/quality_check/resources/scripts/verify_polyglot_registry.py:2945-2948` gives `--execute` the generic help `"Execute declared providers and aggregate live results"`, while `L3057` sets `execute=bool(args.execute or not args.results)`, running every live provider whenever `--results` is absent. | Add read-only `--plan` to `verify_polyglot_registry.py` (printing ordered `provider:capability` steps, `heavy` flag, and non-mutating `_capability_cache.peek` status without running commands, touching `quality_active.json`, or writing receipts), and state default execution vs `--plan` / `--results` explicitly in `--execute` `--help` and `skills/quality_check/SKILL.md`. |
| Contract validation errors and consumer kit-binding test failures hide installed kit version and schema provenance (`#2176`) | `plugin.json:3-4` records `"name": "d3nexus", "version": "1.46.2"`, yet `_provider_manifest_common.py:545-597` (`format_validator_cli_output`), `validate_quality_contract.py`, and `verify_polyglot_registry.py:2835-2898` (`format_compact_output`) emit zero kit version, plugin path, or schema path provenance on `BLOCKED`/`FAIL`. | Add `read_kit_provenance()` in `_provider_manifest_common.py`, include `kit=d3nexus@<version> (<kit_root>)` and `schema=<rel_path>` on non-`PASS` contract validation outputs, emit `KIT_PROVENANCE_HINT:` in `format_compact_output` when a failing capability tail references kit-binding markers (`D3NEXUS_KIT`, `plugins/d3nexus`, `_resolve_d3nexus_kit`, `verify_polyglot_registry.py`, `gate4_receipt.json`), and document consumer rollout checks in `skills/quality_check/SKILL.md`. |
| `check_diff_coverage.py` reports `PASS: diff=100.0%` when `0` executable diff lines are in scope (`#2219`) | `skills/quality_check/resources/scripts/check_diff_coverage.py:1469` sets `diff_coverage_pct = (diff_lh / diff_lf * 100.0) if diff_lf > 0 else 100.0`, returning `PASS` (`diff=100.0%, files=0, lines=0`) when all modified files belong to a language outside `--source-ext` or contain zero measurable lines (`tests/test_check_diff_coverage.py:1001-1035` pins `"diff=100.0%"`). | Track `unmeasured_source_files` (changed non-test source files outside `--source-ext` / `subpackage_prefix`), set `diff_coverage_pct = None` when `diff_lf == 0`, return `NOT_APPLICABLE` (`exit 0`, `not_applicable_reason={"code": "scope_unmodified", ...}`) on diff-only invocations (or `PASS` + `diff=n/a` when workspace/package floors were checked and passed), and propagate `NOT_APPLICABLE` through `verify_polyglot_registry.py`, `validate_web_quality.py`, and `aggregate_quality_results.py`. |
| Coverage ratchet percentages round half-up via `round(..., 2)`, base-branch `pytest` failures mask ratchet checks, and Executive Reports omit per-check failure details (`#2077`) | `skills/quality_check/resources/scripts/check_diff_coverage.py:182-192,1258,1323,1374,1398,1415,1461` rounds measured percentages with `round(..., 2)` (turning `89.026%` into `89.03%`) and formats failure messages at `:.1f%` (`L1313,1364`); `_load_package_floors` (`L1099-1178`) neither validates `floor <= truncate(baseline)` nor provides a floor-truncating writer; and `aggregate_quality_results.py:170-243` renders provider counts without listing failing sub-checks. | Truncate (floor) measured percentages via `Decimal(..., ROUND_FLOOR)` (`truncate_pct(..., 2)`), format floor-breach messages to `:.2f%`, reject `floor > truncate(baseline)` when `baseline` (or `covered`/`total`) is present in `--package-floors` while allowing `floor < baseline`, add `--write-package-floors <path>` floor-truncating ratchet generator, document unmasked ratchet evaluation after `pytest` failures in `skills/python-quality-check/SKILL.md`, and add `## Check Details` to `render_executive_report`. |
| Standing macOS memory-pressure warnings (`level 2`) emit unactionable `host_busy` summaries, leak outer env overrides into nested `verify.sh` suites, and expose unpinned `_run_vpr_cli` calls (`#2240`) | `_host_heavy_semaphore.py:203-220` (`VLH`) isolated default hermetic signals, but `host_busy_reason` (`L267-270`) still reports bare `"memory pressure level 2 at or above 2"` with no top-RSS process list while `verify_polyglot_registry.py:1940-1941` advises `"retry when the host is idle"`. Exporting `D3NEXUS_HOST_MEMORY_GATE=4` for an outer gate leaks into child capabilities (re-enabling the gate when tests pop `D3NEXUS_HEAVY_SLOT_HELD_DIR`), and `tests/test_gfhs_fast_path_and_runner.py:218-233` (`_run_vpr_cli`) strips `PYTEST_CURRENT_TEST` without defaulting host-gate vars to `"0"`. | Sample top-5 RSS processes in `_host_heavy_semaphore.py` on memory-pressure blocks and emit non-decaying operator guidance (stop after 1 memory block and ask Role 1.0 to free memory or approve level `4`); add `--host-memory-gate` / `--host-load-max` outer flags and scrub inherited `D3NEXUS_HOST_MEMORY_GATE` / `D3NEXUS_HOST_LOAD_MAX` from child capability environments and `scripts/verify.sh`; and default both to `"0"` in `test_gfhs_fast_path_and_runner.py:_run_vpr_cli`. |
| Userland `com.d3nexus.oom-guard` `rule_b_critical` low-swap-disk `SIGKILL` kills report `GATE_FAIL` (`capability_failed`) instead of infrastructure `BLOCKED` (`#2440`) | `scripts/macos_oom_guard.py:1157-1172,1243` logs `event_kind: "kill_rule_b"`, `rule: "rule_b_critical"`, `killed_pids`, and `host_snapshot.swap_free_gb` to `~/Library/Logs/d3nexus-oom-guard.jsonl`, whereas `verify_polyglot_registry.py:1968-1973` and `validate_web_quality.py` classify every non-zero child exit (including `-9`, `137`, or Cargo `signal: 9, SIGKILL: kill`) as product `FAIL`. | Correlate `SIGKILL` exits (`returncode in (-9, 137)` or `SIGKILL` / `signal: 9` log markers) against `os.statvfs` free disk GiB and trailing records in `~/Library/Logs/d3nexus-oom-guard.jsonl` (`D3NEXUS_OOM_GUARD_LOG` override), plus optional heavy-capability low-swap-disk preflight, returning `BLOCKED` with code `host_low_swap_disk` and `d3nexus worktree-gc` / `target/debug/incremental` cleanup guidance. |
| Single acceptance test files spawn full `scripts/verify.sh` on `REPO_ROOT`, and `scripts/host_tuning.py:run_bench` runs without holding a host heavy slot (`#2241`) | `tests/test_ohk_docs_and_acceptance.py:350-361` and `tests/test_token_throttling_acceptance.py:835-842` spawn full `bash scripts/verify.sh` on `REPO_ROOT` whenever `VERIFY_SH_ACTIVE != "1"` with no pytest marker (`tests/conftest.py` defines no `spawns_full_suite` marker), and `scripts/host_tuning.py:412-460` (`run_bench`) never acquires `_host_heavy_semaphore.acquire_heavy_capability_slot`. | Register `spawns_full_suite` in `tests/conftest.py` (auto-tagging `FULL_SUITE_SPAWNING_TESTS` in `pytest_collection_modifyitems` so `pytest -m "not spawns_full_suite"` skips both files without editing `test_token_throttling_acceptance.py`), guard `test_ohk_docs_and_acceptance.py:verify_sh_full_result` with a heavy slot, acquire a host heavy slot across `scripts/host_tuning.py:run_bench`, and document `-m "not spawns_full_suite"` in `skills/dispatching-parallel-agents/SKILL.md`. |
| `scripts/verify.sh` runs `test_cehm_e2e_cdp.py` and `test_vlh_host_gate_and_contract_warn_integration.py` inside the parallel worker stampede, has no host-load guard or start-load telemetry, and `test_gfhs_ar_02` enforces a brittle `elapsed < 2.0` wall-clock bound (`#2416`) | `scripts/verify.sh:777-782` lists only `test_gfhs_fast_path_and_runner.py` and `test_phase3_watchdog_se12_and_c7.py` in `TIMING_SENSITIVE_SUITES`; `tests/test_cehm_e2e_cdp.py:403` uses a `15000ms` CDP `waitFor` timeout; `tests/test_gfhs_fast_path_and_runner.py:1167` asserts `elapsed < 2.0`; and `scripts/verify.sh:803-846` neither logs start load nor supports a `host_busy` preflight gate. | Add `tests/test_cehm_e2e_cdp.py` and `tests/test_vlh_host_gate_and_contract_warn_integration.py` to `TIMING_SENSITIVE_SUITES`, widen `test_cehm_e2e_cdp.py` `waitFor` default to `30000ms`, replace `test_gfhs_ar_02` `elapsed < 2.0` with structural re-entrancy assertions (`slot_wait_seconds` absent + `NESTED_OK` + `< 30s` deadlock ceiling), record `start load` in `scripts/verify.sh` output, and add `--host-load-gate` (`D3NEXUS_VERIFY_HOST_LOAD_MAX`) exiting `75` (`BLOCKED: host_busy`) on sustained overload. |
| `gate4-verifier` called a failing test `"unrelated"` without checking `<base_ref>..HEAD` git history, and quality summaries hide cached passes (`#2244`) | `verify_polyglot_registry.py:2860-2882` prints failure tails without cross-checking mentioned paths against `git diff --name-only <merge_base>..HEAD`, `aggregate_quality_results.py` hides `cache_hit` checks in summary tables, and `skills/dev-implementation/references/gate4-semantic-integrity.md` lacks a mandatory git-history attribution rule for `"unrelated"` / `"pre-existing"` / `"flaky"` claims. | Emit `BRANCH_HISTORY_HINT:` (listing branch-modified failing files/packages and commit SHAs) or `FAILURE_ATTRIBUTION_RULE:` in `verify_polyglot_registry.py` failure output, surface `cache_hit` counts and check rows in `aggregate_quality_results.py`, and mandate `git log` / `git diff <base_ref>...HEAD` + base-commit probe evidence in `gate4-semantic-integrity.md`. |
| `FakeOllama.Handler.do_POST` flushes `Content-Length` responses before appending `fake.requests`, causing `IndexError` under CPU contention (`#2441`) | `skills/dev-implementation/resources/scripts/test_local_review.py:62-84` calls `self.reply(...)` (writing `Content-Length` and full payload at `L66,71,81`) before `fake.requests.append(...)` at `L83`, letting `local_review.probe()` return on the client thread before `self.fake.requests` is populated (`L142`). | Via authorized `(amend)` on `test_local_review.py:62-84`, append `(self.path, body, started, time.monotonic())` to `fake.requests` *before* `self.reply(...)` in `/api/show`, `status != 200`, and non-streaming `else` branches, while keeping `fake.requests.append(...)` immediately *after* `self.stream(...)` (before HTTP/1.0 close) so streaming timeout tests (`L194-203`) retain exact elapsed timestamps. |
| `.devtool/state/` directory sentinel snapshots race with `verify_polyglot_registry.py`'s 15-second `quality_active.json` heartbeat (`#2442`) | `tests/test_kfhm_charter_mobile_globs_integration.py:171-183,367,410` (`_snapshot_directory`) hashes every file inside `REPO_ROOT / ".devtool" / "state"`, failing intermittently whenever `verify_polyglot_registry.py` updates `quality_active.json` or `.quality_active.lock` during a full gate run. | Via authorized `(amend)` on `tests/test_kfhm_charter_mobile_globs_integration.py:171-183`, exclude `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` (ignoring transient `FileNotFoundError`), and document `.devtool/state/` ambient telemetry exclusions in `skills/dev-designer/references/design-risk-sections.md`. |

## Shared Contract Warnings

No `shared-contracts/` directory or symlink exists in `ai-agent-tools` (verified on `main` at `349159cd`). All quality-manifest additions (`capability_cache.<cap>.required_outputs` across all 6 `*-quality.schema.json` schemas and optional top-level `base_ref` in `check-quality.schema.json`), CLI flags (`--no-cache`, `--plan`, `--host-memory-gate`, `--host-load-max`, `--write-package-floors`, `verify.sh --host-load-gate`), and report sections (`## Check Details`) are additive version-1 internal kit contracts. Zero shared-contract drift warnings apply.

## Problem Statement and Goals

Across recent polyglot Gate 4 and Pre-Review Gate runs (`v1.38`–`v1.46`), thirteen open observations exposed four reliability gaps in `quality_check`, `check_diff_coverage.py`, `_host_heavy_semaphore.py`, and the kit's own `scripts/verify.sh` test harness:

1. **Unsound worktree cache hits, opaque runner flags, and hardcoded `main` defaults (`#2429`, `#2155`, `#2174`, `#2176`, `#2244`)**: A capability cache hit in a fresh linked worktree marks `rust-core:wasm` `PASS` even when unstored build binaries (`target/.../bindings_wasm.wasm`) do not exist in that worktree, starving downstream `coverage` tests; `--no-cache` and `--plan` do not exist on `verify_polyglot_registry.py` (while omitting `--execute` silently runs the whole gate); omitting `--base-ref` defaults to `"main"` and fails diff checks in `develop` repositories; `cache_hit` status and branch git history hints are hidden from compact/executive summaries; and contract validation failures omit installed kit version and schema provenance.
2. **False-positive `0`-line diff coverage passes and half-up ratchet rounding (`#2219`, `#2077`)**: `check_diff_coverage.py` fabricates `PASS: diff=100.0%` when `0` in-scope executable lines were measured; `round(..., 2)` rounds stored ratchet baselines UP (`0.89026 -> 0.8903`), causing sub-1-line false regressions that stay hidden when base-branch `pytest` runs exit before checking ratchets; and `aggregate_quality_results.py` hides per-check failure summaries behind provider-level counts.
3. **Host memory-pressure dead-ends and misclassified low-swap-disk `SIGKILL`s (`#2240`, `#2440`)**: Standing macOS compressor pressure (`level 2`) blocks Gate 4 runs for 600s with no top-RSS culprit list and misleading `"retry when the host is idle"` advice while outer `D3NEXUS_HOST_MEMORY_GATE=4` overrides leak into nested `verify.sh` pytest runs; meanwhile `com.d3nexus.oom-guard` `rule_b_critical` `SIGKILL` kills under low free swap disk (`< 12–15 GiB`) surface as product `GATE_FAIL` (`capability_failed`) instead of infrastructure `BLOCKED` (`host_low_swap_disk`).
4. **Parallel verification stampedes and test-harness races (`#2241`, `#2416`, `#2441`, `#2442`)**: Running single acceptance test files outside `verify.sh` recursively launches full 264-suite `scripts/verify.sh`; `host_tuning.py:run_bench` runs benchmarks without holding a heavy slot; `test_cehm_e2e_cdp.py` and `test_vlh_host_gate_and_contract_warn_integration.py` contend inside `verify.sh`'s parallel pool while `test_gfhs_ar_02` asserts a brittle `< 2.0s` wall-clock bound; `FakeOllama.Handler.do_POST` races `Content-Length` replies against `fake.requests.append`; and `.devtool/state/` sentinel snapshots race against `quality_active.json` heartbeats.

### Goals

- Make cross-worktree capability caching sound via `required_outputs` presence verification, add `--no-cache` and zero-side-effect `--plan` (`_capability_cache.peek`), auto-derive `base_ref` with fail-closed `BLOCKED` (`unresolved_base_ref`), and surface kit version/schema provenance (`KIT_PROVENANCE_HINT`) plus `<base_ref>..HEAD` branch history hints (`BRANCH_HISTORY_HINT`) and `cache_hit` visibility.
- Report `NOT_APPLICABLE` (with `unmeasured_source_files`) instead of `PASS 100.0%` when `check_diff_coverage.py` measures `0` diff lines, truncate coverage percentages/ratchets DOWN via `Decimal(..., ROUND_FLOOR)` with `floor <= truncate(baseline)` validation and `--write-package-floors`, and surface all failing/cached/`NOT_APPLICABLE` check details in `render_executive_report`.
- Enrich memory-pressure `host_busy` blocks with top-RSS process diagnostics and non-decaying operator guidance, isolate outer host-gate overrides from nested hermetic runs, and correlate `SIGKILL` capability failures against `os.statvfs` and `~/Library/Logs/d3nexus-oom-guard.jsonl` as `BLOCKED` (`host_low_swap_disk`).
- Tag and guard full-suite-spawning acceptance tests (`spawns_full_suite`), hold a host heavy slot in `scripts/host_tuning.py:run_bench`, serialize `test_cehm_e2e_cdp.py` and `test_vlh_host_gate_and_contract_warn_integration.py` in `TIMING_SENSITIVE_SUITES`, replace `elapsed < 2.0` in `test_gfhs_ar_02`, add start-load telemetry + `--host-load-gate` (`exit 75`) to `scripts/verify.sh`, and eliminate the `FakeOllama` (`#2441`) and `.devtool/state/` sentinel (`#2442`) races.

## Approaches Considered and Design Decisions

### Decision 1: Default `--base-ref` Auto-Resolution in Local-Only Git Checkouts (`#2155`)

Consider a local-only repository initialized via `git init -b develop` (or one of the `20+` existing `tmp_path` test suites initialized via `git init -b main`) that has no `origin` remote (`refs/remotes/origin/HEAD` absent) and no `base_ref` in `check_quality.json` or `.agents/contract_map.json`:

| Option | Behaviour in `develop`-only / `main`-only Local Repo | Behaviour When Both `main` & `develop` Exist Without Config / `origin/HEAD` | Existing Test Impact |
|---|---|---|---|
| **Option A (Recommended): 5-Step Resolution with Unambiguous Single-Trunk Probe** | Resolves `--base-ref` -> `check_quality.json` `base_ref` -> `contract_map.json` `base_ref` -> `origin/HEAD` -> single local trunk (`refs/heads/develop` XOR `refs/heads/main`). `develop`-only selects `develop`; `main`-only selects `main`. | Fails closed with `BLOCKED` (`unresolved_base_ref`) before running any capability (also `BLOCKED` if neither exists or ref fails `git rev-parse --verify <ref>^{commit}`). | Zero busywork churn across `20+` `git init -b main` suites while fixing `develop`-based repos and failing closed on ambiguity. |
| **Option B: Strict Config / `origin/HEAD` Only (No Local-Branch Probe)** | Returns `BLOCKED` in every local-only git repo lacking `origin/HEAD` or explicit `base_ref`. | Fails closed with `BLOCKED` (`unresolved_base_ref`). | Breaks `20+` unrelated `tests/test_*.py` suites that omit `--base-ref` on local `tmp_path` repos. |
| **Option C: Prefer `develop` Over `main` Whenever `refs/heads/develop` Exists** | Picks `develop` even in a `main`-trunk repo that happens to have a local `develop` branch. | Silently picks `develop` instead of flagging ambiguity. | Risk of wrong diff base in dual-branch repos without `origin/HEAD`. |

**Recommendation**: **Option A**, because it derives the trunk deterministically from explicit config or `origin/HEAD` first, resolves local single-trunk repos without breaking `20+` hermetic suites, and fails closed (`BLOCKED`) whenever trunk selection is ambiguous or unresolvable.

### Decision 2: `--no-cache` Read-Bypass vs Full Cache Isolation (`#2429`)

When an operator or `gate4-verifier` passes `--no-cache` to `verify_polyglot_registry.py` (or `validate_web_quality.py`) in a fresh worktree:

| Option | Lookup Behaviour | Store Behaviour on Clean Live `PASS` | Consequence |
|---|---|---|---|
| **Option A (Recommended): Bypass Lookup, Refresh Store on Clean `PASS`** | Skips `cache_mod.lookup` (`reason="cache_disabled"`), forcing 100% live execution and materializing all build/test outputs in the active worktree. | Stores the fresh passing generation (matching `release` profile semantics in `G4T-ST-05`) when `closure` is clean and all `artifacts` + `required_outputs` exist. | Heals both the active worktree's missing build outputs and any stale cache record in one run. |
| **Option B: Disable Both Lookup and Store** | Skips `cache_mod.lookup`. | Never updates `<git-common-dir>/d3nexus/quality-cache/`. | Leaves stale/broken records unrefreshed for subsequent normal runs. |

**Recommendation**: **Option A**, matching the established `release` profile cache-refresh contract (`G4T-ST-05`).

## Structural Inventory

- **No new background daemons, external services, or third-party packages (100% Python 3 stdlib).**
- **Quality cache, manifest contract & provenance modules (`skills/quality_check/`, `skills/*-quality-check/`)**:
  - `skills/quality_check/resources/scripts/_capability_cache.py`: `required_outputs` enforcement in `_prepare`, `_serve` (`_miss("required_output_missing")`), and `store`, plus read-only `peek(...)` for `--plan`.
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py`: `"required_outputs"` in `CAPABILITY_CACHE_KEYS` and `_validate_capability_cache`, plus `read_kit_provenance()` and provenance rendering in `format_validator_cli_output`.
  - `skills/{android,flutter,ios,python,rust,web}-quality-check/resources/schemas/*-quality.schema.json`: additive `capability_cache.<cap>.required_outputs` property across all 6 stack schemas.
  - `skills/quality_check/resources/schemas/check-quality.schema.json` & `skills/quality_check/resources/scripts/validate_quality_contract.py`: optional top-level `"base_ref"` registry field and kit/schema provenance metadata on non-`PASS` results.
- **Diff coverage, ratchet floor & aggregation modules**:
  - `skills/quality_check/resources/scripts/check_diff_coverage.py`: `truncate_pct` / `truncate_ratio` (`Decimal` `ROUND_FLOOR`), `baseline` floor-ceiling validation, `--write-package-floors <path>`, `unmeasured_source_files` tracking, and `NOT_APPLICABLE` (`diff_coverage_pct = None`) when `0` diff lines are measured.
  - `skills/quality_check/resources/scripts/aggregate_quality_results.py`: additive `cache_hits` summary and deterministic `## Check Details` section in `render_executive_report` surfacing all `FAIL`, `BLOCKED`, `NOT_APPLICABLE`, and `cache_hit` checks.
- **Host load/memory semaphore, OOM-guard correlation & polyglot runner modules**:
  - `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`: `sample_top_rss_processes(limit=5)`, `HostBusyError.kind` (`"memory_pressure"` | `"load_ratio"`), and `classify_host_pressure_sigkill(...)` (`os.statvfs` + `~/Library/Logs/d3nexus-oom-guard.jsonl` window correlation -> `host_low_swap_disk`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` & `skills/web-quality-check/resources/scripts/validate_web_quality.py`: `resolve_default_base_ref`, `--plan`, `--no-cache`, `--host-memory-gate` / `--host-load-max` with child env scrubbing, `NOT_APPLICABLE` and exit-`75` `BLOCKED` propagation, `host_low_swap_disk` classification, `(cache_hit: <short_sha>)` compact tags, `KIT_PROVENANCE_HINT`, and `BRANCH_HISTORY_HINT`.
- **Benchmarking, `scripts/verify.sh` scheduler, test harnesses & documentation**:
  - `scripts/host_tuning.py`: heavy-slot acquisition around `run_bench` (`L412-460` only).
  - `scripts/verify.sh` & `tests/conftest.py`: `TIMING_SENSITIVE_SUITES` expansion, outer host-gate scrubbing, start-load telemetry, `--host-load-gate` (`exit 75`), `FULL_SUITE_SPAWNING_TESTS` + `spawns_full_suite` marker auto-tagging, and Section `"55"` suite registration.
  - Targeted test harness amendments (`tests/test_check_diff_coverage.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_cehm_e2e_cdp.py`, `tests/test_kfhm_charter_mobile_globs_integration.py`, `skills/dev-implementation/resources/scripts/test_local_review.py`) and skill/reference documentation updates.

## Architecture and Data Flow

```mermaid
flowchart TD
    CLI["verify_polyglot_registry.py<br/>(--execute default | --plan | --results | --no-cache)"] --> BASEREF["resolve_default_base_ref:<br/>1. --base-ref  2. check_quality.json<br/>3. contract_map.json  4. origin/HEAD<br/>5. single local trunk (develop XOR main)"]
    BASEREF -->|"ambiguous or unresolvable"| BLKBASE["Return BLOCKED (unresolved_base_ref)<br/>+ kit=d3nexus@version provenance"]
    BASEREF -->|"resolved commit"| MODE{"--plan dry run?"}
    MODE -->|"yes"| PEEK["Validate manifests & _capability_cache.peek<br/>(no subprocess, no receipt, no state write)"]
    MODE -->|"no (live execute)"| CACHE{"use_cache & lookup?"}
    CACHE -->|"hit & artifacts + required_outputs present"| HIT["Record PASS (cache_hit: reused PASS from sha)<br/>surface in compact + Executive Report"]
    CACHE -->|"miss / required_output_missing / --no-cache"| SLOT["acquire_heavy_capability_slot + HostLoadGate<br/>(scrub outer D3NEXUS_HOST_* from child env)"]
    SLOT -->|"HostBusyError (memory_pressure)"| MEMBLK["BLOCKED (host_busy + top-5 RSS +<br/>1-run Role 1.0 escalation guidance)"]
    SLOT -->|"slot acquired"| SUBPROC["Run capability subprocess"]
    SUBPROC -->|"exit 0 + NOT_APPLICABLE stdout"| NA["Record NOT_APPLICABLE (scope_unmodified)<br/>list unmeasured_source_files (never PASS 100%)"]
    SUBPROC -->|"SIGKILL (-9/137/signal 9) +<br/>oom-guard JSONL / low swap disk"| OOMBLK["BLOCKED (host_low_swap_disk)<br/>+ worktree-gc / incremental cleanup hint"]
    SUBPROC -->|"non-zero product failure"| FAILATTR["Record FAIL + BRANCH_HISTORY_HINT<br/>(+ KIT_PROVENANCE_HINT on kit-binding tests)"]
    SUBPROC -->|"exit 0 PASS"| STORE["Store generation if closure clean &<br/>artifacts + required_outputs exist"]
    HIT --> AGG["aggregate_quality_results.py<br/>(Providers Summary + Check Details)"]
    NA --> AGG
    MEMBLK --> AGG
    OOMBLK --> AGG
    FAILATTR --> AGG
    STORE --> AGG
```

## Component Design

### 1. Capability Cache `required_outputs`, Read-Only `peek`, and Contract Provenance (`#2429`, `#2174`, `#2176`, `#2155`)

1. **Manifest Schema & Validator Parity (`_provider_manifest_common.py`, 6 `*-quality.schema.json`, `check-quality.schema.json`, `validate_quality_contract.py`)**:
   - Extend `CAPABILITY_CACHE_KEYS` (`_provider_manifest_common.py:53-55`) to `frozenset({"closure", "artifacts", "required_outputs", "key_commands"})`.
   - In `_validate_capability_cache()` (`L274-295`), validate optional `required_outputs` as an array of safe relative paths (`is_safe_relative_path(path)` and no glob/pathspec metacharacters `*?[`, matching `closure` path hygiene so every declared output maps to a concrete file or directory path under `repo_root`).
   - Add `"required_outputs"` (`"type": "array", "items": {"type": "string", "minLength": 1}`) under `properties.capability_cache.additionalProperties.properties` in all 6 stack schemas (`android`, `flutter`, `ios`, `python`, `rust`, `web`).
   - Add optional top-level `"base_ref": {"type": "string", "minLength": 1, "pattern": "^[^\\s]+$"}` to `skills/quality_check/resources/schemas/check-quality.schema.json` and `validate_quality_contract.py:validate_registry()` (`allowed_top`, emitting `invalid_base_ref` on empty, whitespace-containing, or non-string values).
   - Add `read_kit_provenance() -> dict[str, str]` in `_provider_manifest_common.py` reading `<kit_root>/plugin.json` (`name`, `version`, `kit_root`), attach `"kit_provenance"` to non-`PASS` validator result dicts, and render `[kit=d3nexus@<version>, schema=<schema_rel_path>]` on the header line of `format_validator_cli_output()` whenever `status != "PASS"` (`#2176`).

2. **Worktree Output Verification & Dry-Run `peek` (`_capability_cache.py`)**:
   - Add `_output_exists(repo_root: Path, rel_path: str) -> bool` returning `True` when `(repo_root / rel_path).is_file() or (repo_root / rel_path).is_dir()` (rejecting broken symlinks because `.exists()` is `False` on dangling symlinks).
   - In `_prepare()`, reject unsafe `required_outputs` via `_has_unsafe_artifact(repo_root, _paths(entry, "required_outputs"))` (`"unsafe_artifact_path"`).
   - In `_serve(..., artifacts, required_outputs)` (`L214-241`):
     - Check non-restored required outputs (`set(required_outputs) - set(artifacts)`) *before* copying any stored `artifacts` into `repo_root`: if any path is missing on disk in the active worktree, return `_miss("required_output_missing")` with zero partial file writes.
     - Restore stored `artifacts`, then verify `all(_output_exists(repo_root, req) for req in required_outputs)` (returning `_miss("required_output_missing")` if absent).
   - In `store()` (`L347-349`), verify `all(_output_exists(repo_root, req) for req in _paths(entry, "required_outputs"))` before writing a cache record, returning `{"stored": False, "reason": "required_output_missing"}` if a passing command failed to materialize a declared output.
   - Add `peek(repo_root, provider_id, capability, entry, command, base_ref, profile, *, uses_base_ref: bool) -> dict[str, Any]` performing the exact read-only validation of `lookup` without copying `artifacts` into `repo_root`, returning `{"would_hit": True, "reason": "hit", "head_sha": ..., "duration": ...}` or `{"would_hit": False, "reason": <miss_reason>, ...}` for `--plan` (`#2174`).

### 2. Diff Coverage `NOT_APPLICABLE`, `ROUND_FLOOR` Ratchets, and Executive Report Details (`#2219`, `#2077`, `#2244`)

1. **Zero-Line Diff Coverage `NOT_APPLICABLE` & Unmeasured File Disclosure (`check_diff_coverage.py`)**:
   - Extend `collect_git_diff_lines()` (`L787-900`) and `_collect_explicit_diff_lines()` (`L916-992`) with an optional `out_of_scope_out: list[str] | None = None` collector recording modified/untracked non-test, non-excluded source files (matching `DEFAULT_SOURCE_EXTS` or `_FILE_FLOOR_EXTRA_EXTS`) that were filtered out by `--source-ext` or `subpackage_prefix`.
   - Add `unmeasured_source_files: list[str] = field(default_factory=list)` and `not_applicable_reason: dict[str, str] | None = None` to `EvaluationResult` (serialized in `to_json_dict()`).
   - In `evaluate_coverage()` (`L1429-1477`), when `min_diff_coverage_pct is not None` and `diff_lf == 0`:
     - Set `diff_coverage_pct = None` (never `100.0`).
     - Determine `other_floors_active = bool(coverage_checked or min_package_coverage_pct > 0.0 or floor_spec.prefix_floors or floor_spec.file_floors)`.
     - Build `detail = f"0 measurable changed lines for source extensions; unmeasured_source_files={unmeasured_files or 'none'}"`.
     - If `not failures and not other_floors_active`: set `status = "NOT_APPLICABLE"` and `not_applicable_reason = {"code": "scope_unmodified", "detail": detail}` (`main()` exits `0` on both `"PASS"` and `"NOT_APPLICABLE"`).
     - In `format_output()` (`L1510-1528`): render `NOT_APPLICABLE: diff=n/a (0 measurable lines in scope; unmeasured_source_files=[...])` on `NOT_APPLICABLE`, or append `diff=n/a (0 measurable lines in scope; unmeasured_source_files=[...])` alongside workspace `coverage=...` when `other_floors_active` passed.

2. **`ROUND_FLOOR` Percentage Truncation & Ratchet Ceiling Validation (`check_diff_coverage.py`)**:
   - Add `truncate_pct(value: float, decimals: int = 2) -> float` and `truncate_ratio_from_counts(covered: int, total: int, decimals: int = 4) -> float` using `decimal.Decimal` with `rounding=decimal.ROUND_FLOOR` (converting exact integer ratios `Decimal(covered) * Decimal(100) / Decimal(total)` where counts are known so `1761 / 1978 = 89.0293...%` always truncates to `89.02` / `0.8902`, never rounding half-up to `89.03` / `0.8903`).
   - Replace `round(..., 2)` on measured percentages (`coverage_pct`, `diff_coverage_pct`, `file_results[*].coverage_pct`, `package_results[*].coverage_pct`, `enforced_coverage_pct`, `custom_floor_results[*].coverage_pct`, `diff_files[*].coverage_pct`) with `truncate_pct(..., 2)`.
   - In `_extract_floor_pct()` / `_load_package_floors()` (`L1085-1178`): when a ratchet entry is a JSON object carrying `"baseline"` (or integer `"covered"` and `"total"` > 0), verify `floor_pct <= truncated_baseline_pct + _FLOAT_EPS`; if `floor_pct` exceeds the truncated baseline (i.e., was rounded UP above the measurement it came from), raise `BlockedError(f"Ratchet floor for {label} ({floor_pct:.2f}%) exceeds truncated baseline ({truncated_baseline_pct:.2f}%); floors must round DOWN")`. Explicitly allow `floor_pct < truncated_baseline_pct` so operators can lower a floor without modifying `"baseline"`.
   - Format floor-breach failure strings (`L1272, 1313, 1364, 1406, 1472`) to `:.2f%` so sub-0.1% ratchet breaches (`89.02% < 89.03%`) never render identically as `89.0% is below floor 89.0%`.
   - Add `--write-package-floors <output_json>` to `check_diff_coverage.py` so automated tooling can generate or refresh `package_floors.json` directly from measured LCOV/XML reports with guaranteed `ROUND_FLOOR` truncation (`4` decimal places in `0..1` ratio form).

3. **Executive Report `## Check Details` & Cache-Hit Visibility (`aggregate_quality_results.py`)**:
   - In `aggregate_results()`, collect `cache_hits` (`[{"provider_id": p_id, "id": cid, "summary": summary}]` for checks whose `summary` starts with `"cache_hit:"`) and `non_pass_checks` (`FAIL`, `BLOCKED`, `NOT_APPLICABLE`), and enrich `FAIL` `decision_trace` to name failing check IDs (`provider 'alpha' failed checks: lint, ratchet`).
   - In `render_executive_report()` (`L193-242`):
     - In `## Providers Summary`, format the `Checks` cell as `f"{chk_cnt} ({hit_cnt} cache_hit)"` when `hit_cnt > 0` (preserving `f"{chk_cnt}"` when `hit_cnt == 0`).
     - Render an additive `## Check Details` section whenever any check has `status != "PASS"` or `summary.startswith("cache_hit:")`, listing deterministic table rows `| Provider | Check | Status | Origin / Summary |` (`live`, `cache_hit`, or `NOT_APPLICABLE` reason + failing check summaries).

### 3. Host Memory Diagnostics, OOM-Guard `SIGKILL` Correlation, and `run_bench` Heavy Slot (`#2240`, `#2440`, `#2241`)

1. **Top-RSS Memory-Pressure Diagnostics (`_host_heavy_semaphore.py`)**:
   - Add `sample_top_rss_processes(limit: int = 5) -> list[str]` invoking `ps -axo pid=,rss=,comm=` (`timeout=2.0`, `check=False`), parsing integer RSS KiB, sorting descending, and formatting `f"{Path(comm).name}(pid={pid}, {rss_kib // 1024}MB)"` (returning `[]` on any `OSError` / `SubprocessError`).
   - Add optional `kind: str = "load_ratio"` and `top_rss: tuple[str, ...] = ()` attributes to `HostBusyError` (`L62-73`), preserving `HostBusyError(reason, waited_seconds)` 2-argument positional compatibility.
   - When `host_busy_reason()` (`L261-271`) trips on `level >= gate.memory_level`, attach top-RSS holders (`memory pressure level 2 at or above 2 [top RSS: ...]`) and set `kind="memory_pressure"` in `wait_for_host_capacity()`.
   - When `kind == "memory_pressure"`, `verify_polyglot_registry.py` (`L1937-1948`) and `validate_web_quality.py` emit:
     `host_busy: <cap> not evaluated; <busy.reason> after waiting <N>s; macOS memory pressure does not decay by waiting — stop after 1 blocked run and ask Role 1.0 to free memory or approve --host-memory-gate 4`
     (keeping `"retry when the host is idle"` unchanged on `kind == "load_ratio"`).

2. **Userland OOM-Guard & Low-Swap-Disk `SIGKILL` Classifier (`_host_heavy_semaphore.py`)**:
   - Add `classify_host_pressure_sigkill(*, returncode: int, log_text: str, repo_root: Path, started_epoch: float, finished_epoch: float, child_pid: int | None = None, env: Mapping[str, str] | None = None) -> dict[str, Any] | None`:
     - Checks whether the failure carries `SIGKILL` evidence: `returncode in (-9, 137)` or `_SIGKILL_LOG_RE` (`\bsignal:\s*9\b`, `\bSIGKILL\b`, `Compile terminated by signal 9`, `Killed:\s*9`) in `log_text`. Returns `None` immediately for non-`SIGKILL` failures.
     - Reads free disk GiB via `os.statvfs(repo_root)` (`free_gib = (st.f_bavail * st.f_frsize) / (1024 ** 3)`).
     - Reads the last `64 KiB` of the OOM-guard audit JSONL (`D3NEXUS_OOM_GUARD_LOG` env override, else `Path(REAL_HOME or HOME) / "Library/Logs/d3nexus-oom-guard.jsonl"`), matching any JSON record with `event_kind` starting with `"kill_"` whose parsed ISO-8601 `timestamp` lies within `[started_epoch - 5.0, finished_epoch + 5.0]` (or whose `pid`, `pgid`, or `killed_pids` matches `child_pid`).
     - Returns `{"code": "host_low_swap_disk", "free_disk_gib": round(free_gib, 2), "oom_rule": rule_or_reason, "message": ...}` when either:
       1. A matching OOM-guard kill record has `rule == "rule_b_critical"` or `host_snapshot.swap_free_gb < 15.0` (or `free_gib < low_disk_floor`, default `15.0` GiB / `D3NEXUS_LOW_SWAP_DISK_GB`), **or**
       2. No audit record was written yet (or daemon log unavailable) while `free_gib < 12.0` GiB (`D3NEXUS_LOW_SWAP_DISK_CRITICAL_GB` override) under active swap (`swap_used_gb >= 1.0` via `sysctl vm.swapusage` on darwin or `D3NEXUS_SIMULATE_SWAP_USED_GB` in hermetic tests).
     - If an OOM-guard kill record matched purely on RAM pressure (`kill_tier1`/`kill_tier2`/`rule_b_sustained` with `free_gib >= 15.0`), returns `{"code": "host_oom_guard_kill", ...}` (`BLOCKED`) naming the OOM-guard rule and victim RSS. Uncorrelated `SIGKILL`s on a healthy disk/RAM host return `None` (preserving product `FAIL`).
   - Also expose `preflight_low_swap_disk(repo_root, env)` for optional pre-heavy-capability fast-blocking when `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` is set (or on live non-hermetic darwin runs when `free_gib < 12.0` and `swap_used_gb >= 1.0`).

3. **Benchmark Heavy-Slot Guard (`scripts/host_tuning.py:run_bench`)**:
   - Import `acquire_heavy_capability_slot`, `resolve_heavy_slot_count`, and `resolve_lock_dir` from `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` inside `run_bench()` (`scripts/host_tuning.py:412-460`, leaving lines `1-411` untouched to avoid any hunk overlap with `Sub-Epic C1b`).
   - Resolve `lock_dir = resolve_lock_dir()` and `slot_count = resolve_heavy_slot_count(lock_dir=lock_dir)` (returning `0` automatically in hermetic unit tests unless `D3NEXUS_LOCK_DIR` or `D3NEXUS_HEAVY_QUALITY_SLOTS` is set). Hold `acquire_heavy_capability_slot(slot_count=slot_count, lock_dir=lock_dir, provider_id="host_tuning", capability="bench", repo_root=cwd)` for the entire `run_bench` loop and export `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(lock_dir.resolve())` into each benchmarked child's `env` when `slot_idx is not None`.

### 4. Polyglot & Web Runner Integration (`verify_polyglot_registry.py`, `validate_web_quality.py`)

- **`resolve_default_base_ref(repo_root, registry_data, explicit_base_ref)` (`#2155`)**:
  - Evaluates in order: (1) explicit `--base-ref`, (2) `registry_data.get("base_ref")`, (3) `.agents/contract_map.json` `base_ref`, (4) `git symbolic-ref --quiet refs/remotes/origin/HEAD` (preferring local `<branch>` if `refs/heads/<branch>` exists, else `origin/<branch>`), (5) single local trunk (`refs/heads/develop` XOR `refs/heads/main`).
  - Before executing live capabilities (or `--plan`) in a git repository, verifies `git rev-parse --verify --quiet <resolved>^{commit}`; on failure or ambiguity, returns `{"status": "BLOCKED", "findings": [{"code": "unresolved_base_ref", "message": ...}], "aggregated": None}` (with `kit_provenance`) before spawning any capability.
  - On `--rebind-if-code-unchanged` without `--base-ref`, defaults to `receipt.get("base_ref")` before calling `resolve_default_base_ref` (eliminating the hardcoded `"main"` at `L2996`).
- **`--plan` & `--no-cache` (`#2174`, `#2429`)**:
  - Add `--plan` (mutually exclusive with `--results`, `--mark-gate4-complete`, `--rebind-if-code-unchanged`) printing JSON or `--compact` `PLAN:` lines using `_capability_cache.peek()` with zero side effects.
  - Add `--no-cache` (`use_cache: bool = True` across `verify_polyglot_execution`, `execute_provider`, `_execute_web_provider`, and `validate_web_quality.run_capabilities`): skips `lookup` while refreshing `store` on clean live `PASS`.
- **Outer-Only Host-Gate Overrides (`#2240`)**:
  - Add `--host-memory-gate {0,2,4}` and `--host-load-max <float>` to `verify_polyglot_registry.py`, and scrub `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and `D3NEXUS_HOST_LOAD_WAIT` from child capability environments in `_build_capability_env()` (and `validate_web_quality.py` subprocesses) so outer operator overrides never activate hermetic child gates.
- **`NOT_APPLICABLE`, Exit-`75` `BLOCKED`, `host_low_swap_disk`, `KIT_PROVENANCE_HINT`, and `BRANCH_HISTORY_HINT` (`#2219`, `#2416`, `#2440`, `#2176`, `#2244`)**:
  - When a capability exits `0` and its output begins with `NOT_APPLICABLE:` (or JSON `"status": "NOT_APPLICABLE"`), record `status="NOT_APPLICABLE"` with `not_applicable_reason={"code": "scope_unmodified", "detail": ...}` and render `GATE_NOT_APPLICABLE: <p>:<c> (<detail>)` in `--compact`.
  - When a capability exits `75` (`EX_TEMPFAIL` from `safe-run` or `verify.sh --host-load-gate`), record `status="BLOCKED"` (`code="host_busy"`).
  - When a capability fails with `SIGKILL` matching `classify_host_pressure_sigkill()`, record `status="BLOCKED"` (`code="host_low_swap_disk"` or `"host_oom_guard_kill"`).
  - In `format_compact_output()`: append ` (cache_hit: <short_sha>)` to cached `GATE_PASS:` lines (`GATE_PASS: <p>:<c>` prefix preserved); append `BRANCH_HISTORY_HINT:` (when failing log paths or sibling package files appear in `git diff --name-only <merge_base>..HEAD`) or `FAILURE_ATTRIBUTION_RULE:` on `GATE_FAIL:`; and append `KIT_PROVENANCE_HINT:` when failing tails reference installed-kit binding markers.

### 5. `scripts/verify.sh` Scheduling, Suite-Spawning Guards, Harness Fixes, and Section `"55"` (`#2241`, `#2416`, `#2441`, `#2442`)

1. **`scripts/verify.sh` Timing Serialization, Start-Load Telemetry & `--host-load-gate` (`#2416`, `#2240`)**:
   - Scrub inherited `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and `D3NEXUS_HOST_LOAD_WAIT` at `scripts/verify.sh` startup (unless `D3NEXUS_VERIFY_KEEP_HOST_GATE=1`) so outer gate overrides never leak into parallel pytest suites.
   - Add `"tests/test_cehm_e2e_cdp.py"` and `"tests/test_vlh_host_gate_and_contract_warn_integration.py"` to `TIMING_SENSITIVE_SUITES` (`scripts/verify.sh:777-782`) so both execute serially after the parallel pool drains, and widen `waitFor` default `timeoutMs` from `15000` to `30000` in `tests/test_cehm_e2e_cdp.py:403`.
   - Record 1-minute load average at suite-scheduler start and include `(start load <load1:.2f>/<cpus>)` in the final suite summary line (preserving `"Ran N test suites"` and `"  ok   == 11–16."` substrings).
   - Add `--host-load-gate` (and `D3NEXUS_VERIFY_HOST_LOAD_MAX` / `D3NEXUS_VERIFY_HOST_LOAD_WAIT`, bypassed automatically when `D3NEXUS_HEAVY_SLOT_HELD_DIR` is set): polls `load1 / cpus` every `5s` up to wait budget before launching suites, printing `BLOCKED: host_busy (...)` and exiting `75` without caching if overloaded.

2. **Suite-Spawning Marker & Heavy-Slot Guard (`#2241`)**:
   - Define `FULL_SUITE_SPAWNING_TESTS = ("tests/test_ohk_docs_and_acceptance.py", "tests/test_token_throttling_acceptance.py")` in `tests/conftest.py` (mirrored in `scripts/verify.sh`), register marker `spawns_full_suite` in `pytest_configure`, and auto-apply `pytest.mark.spawns_full_suite` in `pytest_collection_modifyitems` so `pytest -m "not spawns_full_suite"` skips both modules with zero edits to `tests/test_token_throttling_acceptance.py`.
   - Decorate `test_ohk_ar_03_verify_sh_passes` and `test_ohk_ar_03_integration` in `tests/test_ohk_docs_and_acceptance.py` and acquire `_host_heavy_semaphore.acquire_heavy_capability_slot` inside `verify_sh_full_result()` when `VERIFY_SH_ACTIVE != "1"`.

3. **Targeted Test-Harness Race Amendments (`#2416`, `#2441`, `#2442`)**:
   - `tests/test_gfhs_fast_path_and_runner.py`: default `D3NEXUS_HOST_LOAD_MAX="0"` and `D3NEXUS_HOST_MEMORY_GATE="0"` in `_run_vpr_cli` (`L218-233`), and replace `assert elapsed < 2.0` (`L1167`) with structural re-entrancy assertions (`"slot_wait_seconds"` absent on nested check + `"NESTED_OK"` + `elapsed < 30.0`).
   - `skills/dev-implementation/resources/scripts/test_local_review.py:62-84`: record `fake.requests.append(...)` before `self.reply(...)` in all non-streaming `do_POST` branches and immediately after `self.stream(...)` in the streaming branch.
   - `tests/test_kfhm_charter_mobile_globs_integration.py:171-183`: exclude `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` in `_snapshot_directory` and document the sentinel rule in `skills/dev-designer/references/design-risk-sections.md`.

## Concurrency, Safety Bounds, and Pinned Existing-Test Audit

### 1. Concurrency & Check-Then-Act Audit

- **Atomic Cache Lookup & Non-Partial Materialization (`_capability_cache.py`)**:
  - `lookup()` holds shared `fcntl.flock(LOCK_SH)` on `<cache_root>/.lock` while reading `<provider>__<cap>.json` and copying `artifacts` via `_write_atomically` (`tempfile.mkstemp` + `os.replace`); checking non-artifact `required_outputs` *before* copying `artifacts` ensures a `required_output_missing` miss mutates zero files in `repo_root`, while `peek()` opens no write handles and acquires at most `LOCK_SH`.
- **Heavy-Slot Lock Ordering in `host_tuning.py:run_bench` & `test_ohk_docs_and_acceptance.py`**:
  - `run_bench` acquires `heavy_quality_slot_<k>.lock` once before entering the round loop and sets `D3NEXUS_HEAVY_SLOT_HELD_DIR` in the child environment; nested `verify_polyglot_registry.py` or `verify.sh --host-load-gate` children detect `is_lock_dir_already_held() == True` and skip re-acquiring a slot or load gate, eliminating any nested self-deadlock even at `K=1`.
- **`FakeOllama` Happens-Before Ordering (`#2441`)**:
  - Appending to `fake.requests` *before* `self.wfile.write(data)` in `self.reply(...)` establishes a strict socket happens-before edge: the client thread cannot read `Content-Length` bytes and return from `local_review.probe()` until `fake.requests[-1]` is already visible in memory.

### 2. Worst-Case Numeric Safety Bounds

- **OOM-guard audit tail scan bound**: Reads at most the trailing `65536` bytes (`64 KiB`) of `~/Library/Logs/d3nexus-oom-guard.jsonl` only when a capability already failed with `SIGKILL` (`0` bytes read on passing runs or normal assertion failures; `< 1 ms` I/O on `SIGKILL`).
- **Top-RSS diagnostic bound**: Runs `ps -axo pid=,rss=,comm=` with `timeout=2.0s` at most once when `wait_for_host_capacity` exhausts `gate.wait_seconds` on `memory_pressure` (`0` `ps` invocations when the host is healthy or blocks on `load_ratio`).
- **`ROUND_FLOOR` precision bound**: For any integer line ratio `covered / total` stored at 2-decimal percentage (`0.01%`) or 4-decimal ratio (`0.0001`), `truncate_pct(covered / total * 100, 2) <= (covered / total * 100)` with maximum downward truncation `< 0.01%` (`0.0001`), guaranteeing `0` false-positive ratchet failures when an unchanged or higher ratio is re-measured.
- **`verify.sh` serial tail bound**: Adding `test_cehm_e2e_cdp.py` (`~4.5s`) and `test_vlh_host_gate_and_contract_warn_integration.py` (`~2.5s`) to `TIMING_SENSITIVE_SUITES` adds `<= 8s` serial tail time on an idle 14-core workstation while eliminating `12-minute` full Gate 4 reruns caused by parallel CDP modal timeouts.

### 3. Pinned Existing-Test Audit

| Existing Suite & Anchor | Pinned Assertion on `main` | Compatibility / Authorized `(amend)` |
|---|---|---|
| `tests/test_check_diff_coverage.py:1001-1035` | Asserts `0` measurable diff lines returns `rc_zero == 0` and `"diff=100.0%" in capsys.readouterr().out` (`L500` `83.33` and exact ratios `L204,389,779,812` already match `ROUND_FLOOR`). | **Authorized `(amend)`**: Keep `rc_zero == 0` and assert `"NOT_APPLICABLE:"` + `"diff=n/a"` instead of `"diff=100.0%"` (`#2219`). |
| `tests/test_gfhs_fast_path_and_runner.py:218-233,1164-1168` | `_run_vpr_cli` pops `PYTEST_CURRENT_TEST` without defaulting host-gate env vars to `"0"`; `L1167` asserts `elapsed < 2.0` on nested `ar_02` run. | **Authorized `(amend)`**: Default `D3NEXUS_HOST_LOAD_MAX="0"` and `D3NEXUS_HOST_MEMORY_GATE="0"` in `_run_vpr_cli` (`#2240`) and replace `elapsed < 2.0` with structural re-entrancy assertions + `elapsed < 30.0` non-deadlock bound (`#2416`). |
| `tests/conftest.py:1-33` | Strips ambient `GIT_*` env vars; defines no `spawns_full_suite` marker. | **Authorized `(amend)`**: Register `spawns_full_suite` marker and auto-tag `FULL_SUITE_SPAWNING_TESTS` in `pytest_collection_modifyitems` without touching `tests/test_token_throttling_acceptance.py` (`#2241`). |
| `tests/test_ohk_docs_and_acceptance.py:350-362,405,423` | `verify_sh_full_result` runs `bash scripts/verify.sh --full` on `REPO_ROOT` unlocked when `VERIFY_SH_ACTIVE != "1"`. | **Authorized `(amend)`**: Add `@pytest.mark.spawns_full_suite` and wrap live `verify.sh --full` execution in `acquire_heavy_capability_slot` (`#2241`). |
| `tests/test_cehm_e2e_cdp.py:403` | `waitFor(cdp, expr, label, timeoutMs = 15000)` times out when another session runs browser workloads concurrently. | **Authorized `(amend)`**: Widen default `timeoutMs` to `30000` (`0ms` cost on passing polls) alongside `TIMING_SENSITIVE_SUITES` serialization (`#2416`). |
| `skills/dev-implementation/resources/scripts/test_local_review.py:62-84` | `FakeOllama.Handler.do_POST` calls `self.reply(...)` before `fake.requests.append(...)` (`L194-203` tests streaming duration). | **Authorized `(amend)`**: Record `fake.requests.append(...)` before `self.reply(...)` in non-streaming branches and immediately after `self.stream(...)` in streaming branch (`#2441`). |
| `tests/test_kfhm_charter_mobile_globs_integration.py:171-183,410` | `_snapshot_directory` hashes every file in `.devtool/state/`, racing `quality_active.json` 15s heartbeats. | **Authorized `(amend)`**: Exclude `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` in `_snapshot_directory` (`#2442`). |
| `tests/test_g4t_capability_cache.py:317,395,451,476` | Asserts `check["summary"] == "cache_hit: reused PASS from <sha>"`, uses `"unknown_key"` in `MALFORMED_CAPABILITY_CACHES`, and omits `--base-ref` in `main`-only repo. | **Preserved 100%**: Provider check JSON `summary` stays unchanged; single-local-trunk probe resolves `main` (`#2429`, `#2155`). |
| `tests/test_ghc_runner_integration.py:216-258` | Asserts `load_ratio` `host_busy` summary starts with `"host_busy: test not evaluated; "` and ends with `"retry when the host is idle"`. | **Preserved 100%**: `load_ratio` `host_busy` keeps exact wording; new top-RSS + 1-run escalation text applies specifically to `memory_pressure` `host_busy` (`#2240`). |
| `tests/test_vlh_host_gate_and_contract_warn_integration.py:118-204,641-777` | Tests `resolve_host_load_gate(dict)` per-signal overrides, `st_04`/`ar_02` under ambient env pressure, and `ohk._assert_verify_sh_passes(synthetic)`. | **Preserved 100%**: `resolve_host_load_gate(env)` keeps exact dict semantics while child env scrubbing happens at process spawn (`#2240`, `#2416`). |

## Verification Strategy

Five conflict-free tasks across three execution waves register **Section `"55"`** in `scripts/verify.sh` (leaving Section `"54"` reserved for concurrent `Sub-Epic C1b`):

1. **Wave 1A — Capability Cache `required_outputs`, Dry-Run `peek`, Registry `base_ref` Schema & Kit Provenance (`tests/test_qgcch_cache_and_contract_provenance_integration.py`)**:
   - Parametrized validation across all 6 stack schemas and `validate_<stack>_quality.py` CLIs accepting `capability_cache.<cap>.required_outputs` and rejecting `..` traversal or globs (`#2429`).
   - Two-worktree git integration test: worktree A warms `wasm` cache producing an unstored `target/bindings.wasm` listed in `required_outputs`; fresh linked worktree B misses with `reason == "required_output_missing"` and runs live instead of starving downstream `coverage`, then hits once `target/bindings.wasm` exists (`#2429`).
   - Read-only `peek()` reports `would_hit` / `required_output_missing` without restoring files (`#2174`), `validate_registry` validates optional `base_ref` (`#2155`), and non-`PASS` contract outputs include `d3nexus@<version>` + schema path (`#2176`).
2. **Wave 1B — Diff Coverage `NOT_APPLICABLE`, `ROUND_FLOOR` Ratchets & Executive Report Check Details (`tests/test_qgcch_coverage_and_executive_report_integration.py`)**:
   - Dart LCOV report evaluated on a Python+Markdown git diff (`0` `.dart` lines) returns `status == "NOT_APPLICABLE"`, `diff_coverage_pct is None`, and lists `unmeasured_source_files=["scripts/tool.py"]` instead of `PASS 100.0%` (`#2219`).
   - Ratio `1761 / 1978` (`89.0293%`) truncates to `89.02%` / `0.8902` via `ROUND_FLOOR` and `--write-package-floors`; `--package-floors` rejects a rounded-up `0.8903` floor against `baseline: 0.89026` with `BlockedError` (`exit 2`) while allowing a lowered `0.8800` floor (`#2077`).
   - `render_executive_report()` surfaces `cache_hit` counts in `Providers Summary` and lists all failing sub-checks, `cache_hit` checks, and `NOT_APPLICABLE` checks under `## Check Details` (`#2077`, `#2429`, `#2244`).
3. **Wave 1C — Host Memory Top-RSS Diagnostics, OOM-Guard `SIGKILL` Classification, `run_bench` Heavy Slot & Harness Race Fixes (`tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`)**:
   - Memory-pressure `HostBusyError` (`kind="memory_pressure"`) includes top-RSS process entries and non-decaying 1-run escalation text while `load_ratio` preserves `"retry when the host is idle"` (`#2240`).
   - Simulated `SIGKILL` (`-9`, `137`, and Cargo `exit 101` with `signal: 9, SIGKILL: kill` stderr) correlated with `d3nexus-oom-guard.jsonl` `rule_b_critical` / low free disk classifies as `host_low_swap_disk`, while uncorrelated `SIGKILL` on a healthy host stays `None` (`FAIL`) (`#2440`).
   - `host_tuning.run_bench` acquires `heavy_quality_slot_1.lock` when `D3NEXUS_LOCK_DIR` + `D3NEXUS_HEAVY_QUALITY_SLOTS=1` are set and passes `D3NEXUS_HEAVY_SLOT_HELD_DIR` to children (`#2241`); 100 concurrent `local_review.probe()` calls against `FakeOllama` trigger zero `IndexError` races (`#2441`); and `_snapshot_directory` ignores concurrent `quality_active.json` / `*.lock` mutations (`#2442`).
4. **Wave 2 — Polyglot & Web Runner Integration (`tests/test_qgcch_polyglot_runner_integration.py`)**:
   - `verify_polyglot_registry.py` auto-resolves `develop` from `check_quality.json`, `contract_map.json`, `origin/HEAD`, and single-trunk `develop` repos, and returns `BLOCKED` (`unresolved_base_ref`) before running any capability when both `main` and `develop` exist without config/`origin/HEAD` or when the ref is missing (`#2155`).
   - `--plan` previews ordered capabilities and cache status with zero subprocess/state/receipt writes (`#2174`); `--no-cache` forces live execution across both generic and web providers while refreshing clean cache records (`#2429`); outer `D3NEXUS_HOST_MEMORY_GATE=4` is scrubbed from child capability environments (`#2240`); `NOT_APPLICABLE`, exit `75`, and `host_low_swap_disk` propagate end-to-end (`#2219`, `#2416`, `#2440`); and failing capabilities emit `BRANCH_HISTORY_HINT` and `KIT_PROVENANCE_HINT` (`#2244`, `#2176`).
5. **Wave 3 — `scripts/verify.sh` Scheduling, `spawns_full_suite` Marker, Docs & Section `"55"` Acceptance (`tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py`)**:
   - `TIMING_SENSITIVE_SUITES` includes `test_cehm_e2e_cdp.py` and `test_vlh_host_gate_and_contract_warn_integration.py`; `verify.sh` logs `start load` and exits `75` (`BLOCKED: host_busy`) under `--host-load-gate` overload without writing `.verify_tests_tree_cache` (`#2416`).
   - `pytest --collect-only -m "not spawns_full_suite"` deselects full-suite-spawning acceptance tests across `test_ohk_docs_and_acceptance.py` and `test_token_throttling_acceptance.py` (`#2241`).
   - Skill and reference documentation contracts (`quality_check`, `python-quality-check`, `gate4-speed-guide.md`, `gate4-semantic-integrity.md`, `design-risk-sections.md`, `dispatching-parallel-agents`) and `scripts/verify.sh` Section `"55"` + `--static-only` pass cleanly.

### Proposed 3-Wave / 5-Task Conflict-Free DAG

- **Wave 1 (Parallel, 0 shared files across 3 tasks)**:
  - `task_01_capability_cache_required_outputs_and_schemas` (`_capability_cache.py`, `_provider_manifest_common.py`, 6 `*-quality.schema.json`, `check-quality.schema.json`, `validate_quality_contract.py`)
  - `task_02_diff_coverage_not_applicable_and_ratchet_truncation` (`check_diff_coverage.py`, `aggregate_quality_results.py`, `tests/test_check_diff_coverage.py (amend)`)
  - `task_03_host_pressure_oom_guard_and_bench_slot` (`_host_heavy_semaphore.py`, `scripts/host_tuning.py` `run_bench` only, `test_local_review.py (amend)`, `tests/test_kfhm_charter_mobile_globs_integration.py (amend)`)
- **Wave 2 (Blocked by `task_01`, `task_02`, `task_03`)**:
  - `task_04_polyglot_runner_base_ref_plan_nocache_and_attribution` (`verify_polyglot_registry.py`, `validate_web_quality.py`, `tests/test_gfhs_fast_path_and_runner.py (amend)`)
- **Wave 3 (Blocked by `task_01`..`task_04`)**:
  - `task_05_verify_sh_scheduling_suite_guards_docs_and_section55` (`scripts/verify.sh` Section `"55"`, `tests/conftest.py (amend)`, `tests/test_ohk_docs_and_acceptance.py (amend)`, `tests/test_cehm_e2e_cdp.py (amend)`, skill & reference docs)

## Risks and Dependencies

- **Zero File Overlap with Concurrent `Sub-Epic C1b` (`dispatch_supervision_pool_and_full_auto_safety`, Section `"54"`)**:
  - None of `Sub-Epic C1b`'s forbidden modules (`scripts/{agy_dispatch.py, persona_config.py, dev_config.py, full_auto_mode.py, resume_context.py, token_report.py}`, `skills/dev-implementation/resources/scripts/{manage_worker_pool.py, proof_workspace.py, run_external_review.py}`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, or `tests/test_token_throttling_acceptance.py`) are touched by this epic.
  - The only two shared repository files across both waves have clean structural separation: `scripts/host_tuning.py` (`C1b` edits `_dispatch_intervals` around `L165-195`; `C2b` edits `run_bench` at `L412-460`, separated by `> 200` untouched lines) and `scripts/verify.sh` (`C1b` appends Section `"54"`; `C2b` appends Section `"55"`).
- **Load-Bearing Charter Governance (`.agents/config/charter.json`)**:
  - Because `scripts/verify.sh` and `skills/**/*.md` match `load_bearing_paths` / `behaviour_doc_paths` in `.agents/config/charter.json`, `task_05` will carry `review_tier: "full"` at Stage 2 (`R10`) and trigger cross-family review + `load-bearing-path` disclosure at Gate 5.
- **Post-Merge Observation Closure**:
  - Upon Stage 4 local merge of `quality_gate_cache_coverage_and_host_load` into `main`, close all `13` observations (`2077, 2155, 2174, 2176, 2219, 2240, 2241, 2244, 2416, 2429, 2440, 2441, 2442`) via `./bin/d3nexus obs-close`.

## Non-Goals

- Copying multi-hundred-megabyte compiled `target/` directories or binary build trees into `<git-common-dir>/d3nexus/quality-cache/`; `required_outputs` verifies local worktree existence and falls back to a clean live build when missing rather than bloating `.git/`.
- Modifying `scripts/resume_context.py`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, or `lifecycle_runner.py` owned concurrently by `Sub-Epic C1b`; verifier failure-attribution hints and rules are delivered directly through `verify_polyglot_registry.py`, `aggregate_quality_results.py`, and `gate4-semantic-integrity.md`.
- Changing repository-local coverage wrappers in external consumer repositories (`D3Nexus`, `lyrics-sync`, `nexus`) inside this kit repository; consumer manifest rollouts consume the new `required_outputs`, `base_ref`, and `--write-package-floors` primitives after the kit release lands.

## Shipped Announcement

Quality gate caching across linked worktrees now verifies that required compiled outputs are actually present on disk before reusing a cached pass, offers a zero-side-effect dry-run plan preview and an explicit cache-bypass flag, and derives each repository's default base branch automatically instead of assuming a hardcoded branch name. Changed-line coverage checks now report when no executable lines in the covered language were touched rather than claiming one hundred percent coverage, coverage ratchet floors truncate downward so rounding never invents impossible thresholds, and executive quality reports list every cached, skipped, and failing sub-check alongside installed kit provenance and branch history hints. Host memory warnings and low-disk background memory-guard kills are now surfaced immediately as actionable infrastructure blockers with top memory-holder diagnostics, while timing-sensitive browser suites, benchmark runs, and local review test doubles run cleanly under parallel workstation load.

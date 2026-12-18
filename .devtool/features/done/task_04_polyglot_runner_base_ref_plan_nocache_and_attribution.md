---
id: "task_04_polyglot_runner_base_ref_plan_nocache_and_attribution"
status: "done"
priority: "high"
assignee: null
epic: "quality_gate_cache_coverage_and_host_load"
dueDate: null
created: "2026-12-18T10:45:00+07:00"
modified: "2026-12-18T06:38:46Z"
completedAt: "2026-12-18T06:38:46Z"
labels: ["architecture", "contract", "concurrency", "feature"]
order: "a04"
review_tier: "full"
---

# Task 04: Wire Polyglot and Web Runner resolve_default_base_ref, --plan, --no-cache, Host-Gate Scrubbing, NOT_APPLICABLE Roll-Up, and Failure Attribution

Epic: [quality_gate_cache_coverage_and_host_load](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)

## Requirement Analysis

`skills/quality_check/resources/scripts/verify_polyglot_registry.py` and `skills/web-quality-check/resources/scripts/validate_web_quality.py` currently hardcode omitted `--base-ref` to `"main"` (`Obs 2155`; `LCD-3`), run live execution silently without a `--plan` preview or `--no-cache` bypass (`Obs 2174, 2429`), leak outer `D3NEXUS_HOST_*` overrides into nested capability environments and print generic retry advice on standing memory pressure (`Obs 2240`), fail to propagate `NOT_APPLICABLE`, exit-`75` `host_busy`, and `host_low_swap_disk` `SIGKILL` outcomes (`Obs 2219, 2416, 2440`), and omit `(cache_hit: <short_sha>)`, `BRANCH_HISTORY_HINT:`, and `KIT_PROVENANCE_HINT:` from compact outputs (`Obs 2176, 2244, 2429`):

1. **5-step ancestor-aware `resolve_default_base_ref` (`Obs 2155`; `LCD-3`)**: Auto-derive `base_ref` from `--base-ref` -> `check_quality.json` `base_ref` -> fault-tolerant `.agents/contract_map.json` `base_ref` -> `refs/remotes/origin/HEAD` (`origin/<branch>` when local `<branch>` is a strict ancestor, else `<branch>`) -> single local trunk (`develop` XOR `main`), verify `<ref>^{commit}`, fail closed with `BLOCKED` (`unresolved_base_ref` + `kit_provenance`) before running capabilities when ambiguous/missing, and default `--rebind-if-code-unchanged` to `receipt.get("base_ref")`.
2. **`--plan`, `--no-cache`, outer host-gate flags & child env scrubbing (`Obs 2174, 2429, 2240, 2416`)**: Add read-only `--plan` (`_capability_cache.peek`, mutually exclusive with `--results` / `--mark-gate4-complete` / `--rebind-if-code-unchanged`), clarify `--execute` help, add `--no-cache` (`use_cache: bool = True`, bypassing `lookup` while refreshing `store` on clean live `PASS`) to both `verify_polyglot_registry.py` and `validate_web_quality.py`, add `--host-memory-gate` / `--host-load-max` while scrubbing `D3NEXUS_HOST_*` from child capability environments, emit 1-run Role 1.0 escalation text on `HostBusyError.kind == "memory_pressure"`, and amend `tests/test_gfhs_fast_path_and_runner.py` (`_run_vpr_cli` host-gate defaults + structural `ar_02` assertion).
3. **`NOT_APPLICABLE`, exit `75`, `host_low_swap_disk` & compact attribution hints (`Obs 2219, 2416, 2440, 2176, 2244`)**: Parse `NOT_APPLICABLE:` / `"status": "NOT_APPLICABLE"` capability exits without calling `_capability_cache.store()`, roll up mixed `PASS` + `NOT_APPLICABLE` required providers to `PASS` (`gate4_receipt.json`-compatible) and all-`NOT_APPLICABLE` providers to `NOT_APPLICABLE` with `type="applicability"` evidence, map exit `75` to `BLOCKED` (`host_busy`) and `classify_host_pressure_sigkill` matches to `BLOCKED` (`host_low_swap_disk` / `host_oom_guard_kill`), and surface `(cache_hit: <short_sha>)`, `BRANCH_HISTORY_HINT:` / `FAILURE_ATTRIBUTION_RULE:`, and `KIT_PROVENANCE_HINT:` in `format_compact_output()`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/web-quality-check/resources/scripts/validate_web_quality.py`
- `tests/test_gfhs_fast_path_and_runner.py` (amend) — QGCCH-EC-05 default `D3NEXUS_HOST_LOAD_MAX="0"` and `D3NEXUS_HOST_MEMORY_GATE="0"` in `_run_vpr_cli` at L218-L233 and replace brittle `elapsed < 2.0` wall-clock check with structural re-entrancy assertions + `elapsed < 30.0` at L1164-L1168
- `tests/test_qgcch_polyglot_runner_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md`
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/_capability_cache.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `skills/quality_check/resources/scripts/aggregate_quality_results.py`
- `tests/test_ghc_runner_integration.py`
- `tests/test_polyglot_gate4.py`
- `tests/test_g4t_capability_cache.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- In linked-worktree `develop` workflows, developers frequently fetch `origin/develop` without fast-forwarding their primary checkout's local `develop` branch (`LCD-3`). Selecting `origin/<branch>` in Step 4 whenever `refs/heads/<branch>` is a strict ancestor of `refs/remotes/origin/<branch>` (`git merge-base --is-ancestor`) prevents diff-coverage from comparing against a weeks-old local trunk while still honoring unpushed local trunk commits.
- Keeping `NOT_APPLICABLE` outcomes out of `_capability_cache.store()` (`LCD-3`) prevents `<base_ref>...HEAD` diff-empty passes from being replayed as cached passes on subsequent branches with non-empty diffs.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`3076` lines): `_build_capability_env` (`L1745-L1785`), `execute_provider` (`L1810-L2035`), `_execute_web_provider` (`L2040-L2215`), `verify_polyglot_execution` (`L2550-L2832`), `format_compact_output` (`L2835-L2905`), `parse_args` / `main` (`L2920-L3076`), and new `resolve_default_base_ref`, `plan_polyglot_execution`, `_format_branch_history_hint`, and `_format_kit_provenance_hint`.
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (`1007` lines): `run_capabilities` (`L650-L895`) and `parse_args` / `main` (`L920-L1007`).
  - `tests/test_gfhs_fast_path_and_runner.py` (`1440` lines): `_run_vpr_cli` (`L218-L233`) and `test_gfhs_ar_02_nested_runner_skips_reentrant_slot_wait` (`L1145-L1172`).
- **Downstream Callers**: `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_ghc_runner_integration.py`, `tests/test_polyglot_gate4.py`, `tests/test_g4t_capability_cache.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% line and branch coverage on `resolve_default_base_ref`, `--plan`, `--no-cache`, `_build_capability_env` host-gate scrubbing, `NOT_APPLICABLE` / exit-`75` / `host_low_swap_disk` handling, and `format_compact_output` hints.

### BDD SCENARIOS

Covers: QGCCH-HP-05, QGCCH-HP-06, QGCCH-EC-05, QGCCH-ST-03, QGCCH-FR-04

```gherkin
Scenario: [QGCCH-HP-05] [Tier C - Integration] verify_polyglot_registry resolve_default_base_ref honors 5-step priority with ancestor-aware origin/HEAD and receipt base_ref rebinding
Given temporary git repositories exercising (1) explicit "--base-ref custom-trunk", (2) "check_quality.json" declaring "base_ref: 'develop'", (3) ".agents/contract_map.json" declaring "base_ref: 'release/v1'" (plus a malformed JSON "contract_map.json" falling through cleanly to step 4), (4) "refs/remotes/origin/HEAD -> refs/remotes/origin/develop" where local "develop" is 1 commit behind "origin/develop" (strict ancestor) vs 1 commit ahead of "origin/develop", and (5) a local-only "git init -b develop" repository with no "origin" remote
When "verify_polyglot_registry.py" resolves "base_ref" without "--base-ref" in cases (2) through (5), with "--base-ref" in case (1), and runs "--rebind-if-code-unchanged" on a metadata commit whose "gate4_receipt.json" recorded "base_ref: 'develop'"
Then cases (1), (2), (3), and (5) resolve "custom-trunk", "develop", "release/v1", and "develop" respectively, malformed "contract_map.json" falls through without "JSONDecodeError", step (4) selects "origin/develop" when local "develop" is behind and "develop" when local "develop" is ahead, and "--rebind-if-code-unchanged" rebinds cleanly using "develop"

Scenario: [QGCCH-HP-06] [Tier C - Integration] verify_polyglot_registry --plan previews dry-run cache status without side effects and --no-cache forces live execution while refreshing cache records
Given a temporary git repository with a cached generic provider capability "core:lint" and a web provider capability "web:lint" where "core:lint" already has a valid cache hit at HEAD
When "verify_polyglot_registry.py --plan --compact" runs first, followed by "verify_polyglot_registry.py --execute --no-cache --compact" and a subsequent normal "verify_polyglot_registry.py --execute --compact"
Then "--plan" exits with code 0, outputs "PLAN:" lines showing "core:lint" as "would_hit" without spawning capability commands, creating "gate4_receipt.json", or writing ".devtool/state/quality_active.json"
And "--no-cache" executes both "core:lint" and "web:lint" live (invocation counters increment by 1) and refreshes the cache store so the subsequent normal run hits the cache and prints "GATE_PASS: core:lint (cache_hit: "

Scenario: [QGCCH-EC-05] [Tier C - Integration] Outer --host-memory-gate and D3NEXUS_HOST_* overrides do not leak into child capabilities and memory_pressure host_busy emits 1-run escalation guidance
Given "verify_polyglot_registry.py" invoked with "--host-memory-gate 4" (or "D3NEXUS_HOST_MEMORY_GATE=4" and "D3NEXUS_HOST_LOAD_MAX=0.85") running a capability script that inspects "os.environ", alongside a simulated memory-pressure level 2 block vs a load-ratio block
When the capability executes in the first run and the two blocked runs format their provider check summaries
Then the child capability observes "D3NEXUS_HOST_MEMORY_GATE", "D3NEXUS_HOST_LOAD_MAX", and "D3NEXUS_HOST_LOAD_WAIT" absent from "os.environ", and "tests/test_gfhs_fast_path_and_runner.py" passes with structural re-entrancy assertions and host-gate defaults pinned to "0"
And the memory-pressure block summary includes "[top RSS:" and "stop after 1 blocked run and ask Role 1.0", while the load-ratio block summary ends with "retry when the host is idle"

Scenario: [QGCCH-ST-03] [Tier C - Integration] verify_polyglot_registry keeps NOT_APPLICABLE out of capability cache, writes and certifies gate4_receipt.json on mixed PASS+NOT_APPLICABLE, and maps exit 75 and OOM SIGKILL to BLOCKED
Given a clean polyglot git repository with capability cache enabled and a valid negative-proof receipt fixture where `core:lint` exits 0 (`PASS`) and `core:diff_cov` exits 0 printing `"NOT_APPLICABLE: diff=n/a (0 measurable lines in scope)"`, plus separate runs where a capability exits 75 (`EX_TEMPFAIL`) or exits `-9` with a PID-matched `rule_b_critical` `d3nexus-oom-guard.jsonl` entry
When `verify_polyglot_registry.py --execute --profile epic --compact` runs first on the mixed repo followed by a separate `verify_polyglot_registry.py --mark-gate4-complete` call, and `--execute --compact` runs on the exit-75, OOM-SIGKILL, and all-`NOT_APPLICABLE` optional-provider repos
Then the mixed `--execute` run yields overall `"PASS"`, writes `gate4_receipt.json` with `"status": "PASS"`, prints `GATE_NOT_APPLICABLE: core:diff_cov`, stores `core__lint.json` in the capability cache while never creating `core__diff_cov.json`, passes `validate_provider_result` (including `type="applicability"` evidence when all checks of a provider are `NOT_APPLICABLE`), and the subsequent `--mark-gate4-complete` call exits 0 stamping `"gate4_complete": true`
And both the exit-75 run (`code="host_busy"`) and the OOM-SIGKILL run (`code="host_low_swap_disk"`) yield overall `"BLOCKED"` (exit code 2) instead of `"FAIL"`

Scenario: [QGCCH-FR-04] [Tier C - Integration] verify_polyglot_registry fails closed with BLOCKED unresolved_base_ref on ambiguous dual trunks and emits BRANCH_HISTORY_HINT and KIT_PROVENANCE_HINT on failures
Given (a) a local git repository containing both `refs/heads/main` and `refs/heads/develop` with no `--base-ref`, no `base_ref` config, and no `origin/HEAD`, and (b) a feature branch modifying `pkg/calc.py` whose failing test output references `pkg/calc.py` and `_resolve_d3nexus_kit` / `D3NEXUS_KIT`
When `verify_polyglot_registry.py --execute --compact` runs on repository (a) and on repository (b) (`--base-ref main`)
Then repository (a) returns `"status": "BLOCKED"` with finding code `"unresolved_base_ref"` and `kit_provenance` before executing any capability subprocess
And repository (b) emits `"GATE_FAIL:"` followed by `"BRANCH_HISTORY_HINT:"` naming `pkg/calc.py` and `"KIT_PROVENANCE_HINT:"` naming `d3nexus@<version>`
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_polyglot_runner_integration.py::test_qgcch_hp_05_resolve_default_base_ref_priority_and_ancestor_aware_origin_head` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_polyglot_runner_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py tests/test_ghc_runner_integration.py tests/test_polyglot_gate4.py tests/test_g4t_capability_cache.py tests/test_vlh_host_gate_and_contract_warn_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_gfhs_fast_path_and_runner.py tests/test_qgcch_polyglot_runner_integration.py && ruff format --check skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_gfhs_fast_path_and_runner.py tests/test_qgcch_polyglot_runner_integration.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_gfhs_fast_path_and_runner.py tests/test_qgcch_polyglot_runner_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qgcch-task-04.xml tests/test_qgcch_polyglot_runner_integration.py` | exit 0; results build/test-results/qgcch-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `LCD-3`)**:
  - Change `--base-ref` CLI default from `"main"` to `None`, and implement `resolve_default_base_ref(repo_root: Path, registry_data: Mapping[str, Any] | None, explicit_base_ref: str | None) -> tuple[str | None, str | None]`:
    1. Non-empty `explicit_base_ref` -> `(explicit_base_ref.strip(), None)`.
    2. Non-empty `registry_data.get("base_ref")` -> `(val.strip(), None)`.
    3. `.agents/contract_map.json` `base_ref`: wrap `read_text` + `json.loads` in `try/except (OSError, UnicodeError, json.JSONDecodeError)` and verify `isinstance(doc, dict)` and `isinstance(doc.get("base_ref"), str)` -> `(val.strip(), None)`.
    4. `git symbolic-ref --quiet refs/remotes/origin/HEAD` (`refs/remotes/origin/<branch>`): if both `refs/remotes/origin/<branch>` and `refs/heads/<branch>` resolve via `git rev-parse --verify --quiet <ref>^{commit}`, select `f"origin/{branch}"` when `local_sha != remote_sha` and `git merge-base --is-ancestor <local_sha> <remote_sha>` exits `0`, otherwise `<branch>` (falling back to whichever single ref exists).
    5. Unambiguous single local trunk: check `refs/heads/develop` and `refs/heads/main`; if exactly one exists, select it; if both exist without Steps 1–4, return `(None, "Ambiguous default base_ref: both local 'develop' and 'main' branches exist without --base-ref, check_quality.json base_ref, contract_map.json base_ref, or origin/HEAD")`.
    - In a git repository, verify `git rev-parse --verify --quiet <resolved>^{commit}` and return `{"status": "BLOCKED", "findings": [{"code": "unresolved_base_ref", "message": ...}], "kit_provenance": read_kit_provenance(), "aggregated": None}` before running any capability when unresolved. On `--rebind-if-code-unchanged` without `--base-ref`, read `receipt.get("base_ref")` first before calling `resolve_default_base_ref`.
  - Add `--plan` (mutually exclusive with `--results`, `--mark-gate4-complete`, `--rebind-if-code-unchanged`), updating `--execute` `--help` to state that live execution is the default unless `--plan` or `--results` is passed. `--plan` calls `_capability_cache.peek()` (rendering `"would_hit"` when `True`, `"key_commands_unprobed"` when `None`, or `"miss:<reason>"` when `False` without executing any capability or `key_commands` subprocess) and writes zero files/receipts/state.
  - Add `--no-cache` (`use_cache=not args.no_cache`, threaded to `validate_web_quality.py --no-cache`) skipping `cache_mod.lookup()` while still calling `cache_mod.store()` on clean live `PASS`.
  - Add `--host-memory-gate {0,2,4}` and `--host-load-max <float>` applied to the outer runner's gate resolution only, and pop `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and `D3NEXUS_HOST_LOAD_WAIT` in `_build_capability_env()` (and `validate_web_quality.py` child env). When `HostBusyError.kind == "memory_pressure"`, emit the 1-run Role 1.0 escalation guidance while keeping `"retry when the host is idle"` on `kind == "load_ratio"`.
  - Detect `NOT_APPLICABLE:` stdout prefix (or JSON `"status": "NOT_APPLICABLE"`) on `returncode == 0`, set check `status = "NOT_APPLICABLE"` and `not_applicable_reason = {"code": "scope_unmodified", "detail": ...}`, never pass `NOT_APPLICABLE` to `cache_mod.store()`, roll up mixed `PASS` + `NOT_APPLICABLE` checks to provider `"PASS"` and all-`NOT_APPLICABLE` checks to provider `"NOT_APPLICABLE"` with `evidence` entry `{"id": f"{p_id}-applicability", "type": "applicability", "source": "scope_unmodified", "location": first_rel_log}`, and render `GATE_NOT_APPLICABLE: <p>:<c> (<detail>)` in `format_compact_output()`.
  - Map child exit `75` to `BLOCKED` (`code="host_busy"`) and `classify_host_pressure_sigkill()` matches to `BLOCKED` (`code=match["code"]`).
  - In `format_compact_output()`, append ` (cache_hit: <short_sha>)` on cached `GATE_PASS:` checks (keeping check JSON `summary` unchanged for `test_g4t_capability_cache.py`), append `BRANCH_HISTORY_HINT:` (when `git diff --name-only <merge_base>..HEAD` shares files or parent directories with paths mentioned in the failing log tail) or `FAILURE_ATTRIBUTION_RULE:` on `GATE_FAIL:`, and append `KIT_PROVENANCE_HINT:` when the failing tail mentions `D3NEXUS_KIT`, `plugins/d3nexus`, `_resolve_d3nexus_kit`, `verify_polyglot_registry.py`, or `gate4_receipt.json`.
- **Source (`tests/test_gfhs_fast_path_and_runner.py:218-233, 1164-1168`)**:
  - In `_run_vpr_cli()`, apply `merged_env.setdefault("D3NEXUS_HOST_LOAD_MAX", "0")` and `merged_env.setdefault("D3NEXUS_HOST_MEMORY_GATE", "0")` before merging explicit caller `env` overrides; in `test_gfhs_ar_02`, assert `"slot_wait_seconds"` not in nested check, `"NESTED_OK"` in output, and `elapsed < 30.0`.

## Definition of Done

- [x] `resolve_default_base_ref()` honors the 5-step ancestor-aware order, tolerates malformed `contract_map.json`, rebinds from `receipt["base_ref"]`, and fails closed with `BLOCKED` (`unresolved_base_ref`) on ambiguous or missing refs (V2, V3) — V2 exit 0 (5 passed), V3 exit 0 (126 passed)
- [x] `--plan` previews capabilities via `_capability_cache.peek()` with zero side effects, and `--no-cache` bypasses lookup while refreshing clean cache records across generic and web providers (V2) — V2 exit 0 (5 passed)
- [x] Outer `--host-memory-gate` / `--host-load-max` and `D3NEXUS_HOST_*` overrides are scrubbed from child capabilities, and `memory_pressure` `host_busy` emits top-RSS + 1-run escalation text (V2, V3) — V2 exit 0 (5 passed), V3 exit 0 (126 passed)
- [x] `NOT_APPLICABLE` (non-cached, schema-valid, receipt-compatible), exit `75` (`host_busy`), `host_low_swap_disk` (`BLOCKED`), `(cache_hit: <sha>)`, `BRANCH_HISTORY_HINT:`, and `KIT_PROVENANCE_HINT:` work end-to-end (V2, V3) — V2 exit 0 (5 passed), V3 exit 0 (126 passed)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across Allowed files (V4) — V4 exit 0 (ruff check/format + mypy 0 issues)
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qgcch-task-04.xml` (V5) — V5 exit 0 (5/5 BDD traceability PASS, JUnit XML written)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/quality_gate_cache_coverage_and_host_load/task_01_capability_cache_required_outputs_and_schemas.md), [Task 02](../../epic/quality_gate_cache_coverage_and_host_load/task_02_diff_coverage_not_applicable_and_ratchet_truncation.md), [Task 03](../../epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md) (Wave 2).

## References & Rollback

- Reference HLD: [quality_gate_cache_coverage_and_host_load.md](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)
- Rollback: Revert `verify_polyglot_registry.py`, `validate_web_quality.py`, and `tests/test_gfhs_fast_path_and_runner.py`; delete `tests/test_qgcch_polyglot_runner_integration.py`.

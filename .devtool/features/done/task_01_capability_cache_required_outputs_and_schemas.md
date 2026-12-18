---
id: "task_01_capability_cache_required_outputs_and_schemas"
status: "done"
priority: "high"
assignee: null
epic: "quality_gate_cache_coverage_and_host_load"
dueDate: null
created: "2026-12-18T10:45:00+07:00"
modified: "2026-12-18T05:53:20Z"
completedAt: "2026-12-18T05:53:20Z"
labels: ["architecture", "contract", "feature"]
order: "a01"
review_tier: "full"
---

# Task 01: Add Capability Cache required_outputs Closure, Read-Only peek, base_ref Schema, and Kit Provenance

Epic: [quality_gate_cache_coverage_and_host_load](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)

## Requirement Analysis

Cross-worktree capability cache hits currently reuse `PASS` generations in fresh linked worktrees even when unstored build side-effect files or non-empty build directories (`target/.../bindings_wasm.wasm`, `pkg/`) do not exist in that worktree (`Obs 2429`), `verify_polyglot_registry.py --plan` needs a zero-side-effect dry-run cache probe (`Obs 2174`), `check_quality.json` rejects an optional top-level `"base_ref"` key (`Obs 2155`), and contract validation failures hide installed `d3nexus` kit version and schema provenance (`Obs 2176`). Extend `CAPABILITY_CACHE_KEYS`, `_validate_capability_cache()`, and all 6 stack schemas (`*-quality.schema.json`) with `required_outputs`; enforce file or non-empty-directory presence via `_output_exists()` in `_capability_cache._serve()` (`_miss("required_output_missing")` with zero partial artifact writes), `store()`, and new read-only `peek()`; add optional top-level `base_ref` to `check-quality.schema.json` and `validate_quality_contract.validate_registry()`; and surface `read_kit_provenance()` (`[kit=d3nexus@<version>, schema=<rel_path>]`) on non-`PASS` contract outputs.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_capability_cache.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/resources/scripts/validate_quality_contract.py`
- `skills/quality_check/resources/schemas/check-quality.schema.json`
- `skills/android-quality-check/resources/schemas/android-quality.schema.json`
- `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json`
- `skills/ios-quality-check/resources/schemas/ios-quality.schema.json`
- `skills/python-quality-check/resources/schemas/python-quality.schema.json`
- `skills/rust-quality-check/resources/schemas/rust-quality.schema.json`
- `skills/web-quality-check/resources/schemas/web-quality.schema.json`
- `tests/test_g4t_capability_cache.py` (amend) — QGCCH-AR-01 add required_outputs to expected capability_cache entry_schema properties set at L686-L690
- `tests/test_qgcch_cache_and_contract_provenance_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md`
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md`
- `plugin.json`
- `skills/quality_check/resources/scripts/test_validate_quality_contract.py`
- `skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Checking `set(required_outputs) - set(artifacts)` via `_output_exists()` *before* copying stored `artifacts` into `repo_root` ensures a `required_output_missing` cache miss leaves `repo_root` completely unmutated, and requiring `any(target.iterdir())` for directory targets prevents an empty leftover `pkg/` or `target/` folder after a branch switch from satisfying `required_outputs`.
- Carry the epic's `.devtool/state/` live-store `tmp_path` sentinel (`QGCCH-HP-01`, excluding ambient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, `.tmp-*`) to prove zero multi-worktree cache operations escape `tmp_path`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_capability_cache.py` (`381` lines): `_paths` / `_has_unsafe_artifact` (`L128-L148`), `_prepare` (`L150-L174`), `_serve` (`L214-L241`), `lookup` (`L244-L315`), `store` (`L318-L381`), and new `_output_exists` + `peek`.
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`597` lines): `CAPABILITY_CACHE_KEYS` (`L53-L55`), `_validate_capability_cache` (`L249-L313`), `format_validator_cli_output` (`L545-L597`), and new `read_kit_provenance`.
  - `skills/quality_check/resources/scripts/validate_quality_contract.py` (`1112` lines): `validate_registry` (`L68-L150`) and CLI result formatting (`L1045-L1112`).
  - `skills/android-quality-check/resources/schemas/android-quality.schema.json` (`347` lines): `properties.capability_cache` (`L37-L76`).
  - `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json` (`347` lines): `properties.capability_cache` (`L37-L76`).
  - `skills/ios-quality-check/resources/schemas/ios-quality.schema.json` (`342` lines): `properties.capability_cache` (`L37-L76`).
  - `skills/python-quality-check/resources/schemas/python-quality.schema.json` (`381` lines): `properties.capability_cache` (`L46-L85`).
  - `skills/rust-quality-check/resources/schemas/rust-quality.schema.json` (`387` lines): `properties.capability_cache` (`L37-L76`).
  - `skills/web-quality-check/resources/schemas/web-quality.schema.json` (`382` lines): `properties.capability_cache` (`L37-L76`).
  - `tests/test_g4t_capability_cache.py` (`1322` lines): `test_g4t_ec_10_malformed_capability_cache_is_rejected_by_every_validator` (`L680-L695`).
- **Downstream Callers**: `tests/test_g4t_capability_cache.py`, `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `_output_exists`, `_serve`, `store`, `peek`, `_validate_capability_cache`, `validate_registry` (`base_ref`), and `read_kit_provenance`.

### BDD SCENARIOS

Covers: QGCCH-HP-01, QGCCH-HP-02, QGCCH-EC-01, QGCCH-AR-01, QGCCH-FR-01

```gherkin
Scenario: [QGCCH-HP-01] [Tier C - Integration] Linked-worktree capability cache lookup misses with required_output_missing when unstored build outputs are absent and hits once materialized without escaping tmp_path
Given a temporary primary git repository in "tmp_path" with a linked second worktree "wt_b" sharing "<git-common-dir>/d3nexus/quality-cache/", a cache entry declaring "closure: ['src/lib.rs']", "artifacts: ['build/report.json']", and "required_outputs: ['target/bindings.wasm', 'pkg']", and a pre-run snapshot of the checkout ".devtool/state/" directory (excluding transient "quality_active.json" and "*.lock")
When worktree A materializes "build/report.json", "target/bindings.wasm", and "pkg/index.js" and calls "_capability_cache.store()", and fresh linked worktree "wt_b" (where "target/bindings.wasm" and "pkg/" do not exist) calls "_capability_cache.lookup()" first before building and a second time after creating "target/bindings.wasm" and "pkg/index.js"
Then the first "lookup()" in "wt_b" returns "hit" equal to False and "reason" equal to "required_output_missing" without writing "build/report.json" into "wt_b"
And the second "lookup()" in "wt_b" returns "hit" equal to True, restores "wt_b/build/report.json" byte-for-byte, and leaves the live checkout ".devtool/state/" snapshot byte-identical

Scenario: [QGCCH-HP-02] [Tier C - Integration] Read-only _capability_cache.peek reports would_hit, required_output_missing, and key_commands_unprobed without copying artifacts or spawning key_commands
Given a warmed capability cache generation in "<git-common-dir>/d3nexus/quality-cache/" storing "artifacts: ['build/out.txt']" and requiring "required_outputs: ['dist/app.wasm']" across linked worktrees "wt_ready" (containing "dist/app.wasm" but not "build/out.txt") and "wt_cold" (missing both files), plus a second cache entry declaring "key_commands: [['python3', '-c', 'open(\"ran_key_cmd\", \"w\").write(\"1\")']]" with an existing cache record on "wt_ready"
When "_capability_cache.peek()" executes against "wt_ready" and "wt_cold" for the first entry and against "wt_ready" for the "key_commands" entry
Then "peek()" on "wt_ready" returns "would_hit" equal to True and "reason" equal to "hit", "peek()" on "wt_cold" returns "would_hit" equal to False and "reason" equal to "required_output_missing", and "wt_ready/build/out.txt" and "wt_cold/build/out.txt" remain absent on disk
And "peek()" on the "key_commands" entry returns "would_hit" equal to None and "reason" equal to "key_commands_unprobed" while "wt_ready/ran_key_cmd" is never created on disk

Scenario: [QGCCH-EC-01] [Tier C - Integration] Empty leftover required_outputs directory or broken symlink triggers required_output_missing on both lookup and store
Given a temporary git worktree with a cache entry declaring "required_outputs: ['pkg', 'target/out.wasm']" where "pkg/" exists as an empty directory (or "target/out.wasm" is a dangling symlink)
When "_capability_cache.store()" is called after a simulated command that failed to populate "pkg/", and "_capability_cache.lookup()" is called against a pre-existing cache record when "pkg/" in the target worktree is an empty directory
Then "store()" returns "stored" equal to False with "reason" equal to "required_output_missing"
And "lookup()" returns "hit" equal to False with "reason" equal to "required_output_missing"

Scenario: [QGCCH-AR-01] [Tier C - Integration] All 6 stack quality schemas and check-quality.schema.json validate required_outputs and optional base_ref while rejecting unsafe paths
Given all 6 `skills/*-quality-check/resources/schemas/*-quality.schema.json` files, all 6 `validate_<stack>_quality.py` CLIs, `check-quality.schema.json`, and `validate_quality_contract.py`
When manifests containing valid `capability_cache.build.required_outputs: ["dist/app.wasm", "pkg"]` and `check_quality.json` containing `"base_ref": "develop"` are validated, followed by manifests containing `"../outside"`, `"pkg/*.wasm"`, or `"base_ref": "bad ref"`
Then all 6 stack validators and `validate_registry()` return `"PASS"` on the valid manifests and registry
And every validator rejects `"../outside"` and `"pkg/*.wasm"` with `invalid_capability_cache` (`BLOCKED`), and `validate_registry()` rejects `"base_ref": "bad ref"` with `invalid_base_ref` (`BLOCKED`)

Scenario: [QGCCH-FR-01] [Tier C - Integration] Contract validation errors surface installed d3nexus kit version and schema path provenance
Given `plugin.json` declaring `"name": "d3nexus"` and `"version"` at the kit root and a malformed `.agents/quality/python-quality.json` (plus a malformed `.agents/quality/check_quality.json`)
When `validate_python_quality.py` and `validate_quality_contract.py` validate the malformed files in both JSON and text CLI modes
Then JSON output includes `kit_provenance` with `name == "d3nexus"`, `version` matching `plugin.json`, and `schema` naming the relative `.schema.json` path
And text CLI output includes `[kit=d3nexus@<version>, schema=` on the non-`PASS` status line while valid `PASS` runs remain unchanged
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_cache_and_contract_provenance_integration.py::test_qgcch_hp_01_linked_worktree_required_outputs_and_live_store_sentinel` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_cache_and_contract_provenance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_capability_cache.py skills/quality_check/resources/scripts/test_validate_quality_contract.py skills/quality_check/resources/scripts/test_quality_provider_acceptance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/_capability_cache.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_g4t_capability_cache.py tests/test_qgcch_cache_and_contract_provenance_integration.py && ruff format --check tests/test_g4t_capability_cache.py tests/test_qgcch_cache_and_contract_provenance_integration.py && mypy skills/quality_check/resources/scripts/_capability_cache.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_g4t_capability_cache.py tests/test_qgcch_cache_and_contract_provenance_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qgcch-task-01.xml tests/test_qgcch_cache_and_contract_provenance_integration.py` | exit 0; results build/test-results/qgcch-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/_provider_manifest_common.py`, `L53-L55`, `L249-L313`, `L545-L597`)**:
  - Update `CAPABILITY_CACHE_KEYS = frozenset({"closure", "artifacts", "required_outputs", "key_commands"})` (preserving rejection of `"unknown_key"` in `tests/test_g4t_capability_cache.py`).
  - In `_validate_capability_cache()`, validate optional `required_outputs` as a `list` of non-empty `str` items satisfying `is_safe_relative_path(item)` and containing zero glob/pathspec metacharacters (`*`, `?`, `[`, leading `:`), emitting `invalid_capability_cache` on any violation.
  - Add `read_kit_provenance(schema_path: Path | str | None = None) -> dict[str, str]` resolving `kit_root = Path(__file__).resolve().parents[4]`, reading `plugin.json` (`name` default `"d3nexus"`, `version` default `"unknown"`), and computing repo-relative `schema` string when `schema_path` is supplied.
  - Attach `"kit_provenance": read_kit_provenance(schema_path)` to validator return dicts whenever `result["status"] != "PASS"`, and append ` [kit={name}@{version}, schema={schema}]` on the non-`PASS` header line in `format_validator_cli_output()` while leaving `PASS` outputs unchanged.
- **New contract (`skills/*-quality-check/resources/schemas/*-quality.schema.json`, `check-quality.schema.json`, `validate_quality_contract.py`)**:
  - Add `"required_outputs": {"type": "array", "items": {"type": "string", "minLength": 1}}` inside `properties.capability_cache.additionalProperties.properties` across all 6 stack schemas.
  - Add optional top-level `"base_ref": {"type": "string", "minLength": 1, "pattern": "^[^\\s]+$"}` to `check-quality.schema.json` and `allowed_top` in `validate_quality_contract.validate_registry()` (`L68-L90`), emitting `invalid_base_ref` (`BLOCKED`) if `"base_ref"` is present and not a non-empty whitespace-free string, and attaching `kit_provenance` on non-`PASS` `validate_quality_contract.py` outputs.
- **Source (`skills/quality_check/resources/scripts/_capability_cache.py`, `L150-L245`, `L318-L381`)**:
  - Add `_output_exists(repo_root: Path, rel_path: str) -> bool`: let `target = repo_root / rel_path`; return `True` if `target.is_file()` (returns `False` on dangling symlinks); if `target.is_dir()`, return `bool(any(target.iterdir()))` inside `try/except OSError: return False`; else `False`.
  - In `_prepare()`, validate `_has_unsafe_artifact(repo_root, _paths(entry, "required_outputs"))` -> `None, _miss("unsafe_artifact_path")`.
  - In `_serve()`, check `non_restored = [r for r in required_outputs if r not in set(artifacts)]`; if `any(not _output_exists(repo_root, r) for r in non_restored)`, return `_miss("required_output_missing")` *before* copying `artifacts`; after restoring `artifacts`, check `all(_output_exists(repo_root, r) for r in required_outputs)` -> `_miss("required_output_missing")` if false.
  - In `store()`, check `all(_output_exists(repo_root, r) for r in _paths(entry, "required_outputs"))` before writing cache files, returning `{"stored": False, "reason": "required_output_missing"}` when false.
  - Add `peek(repo_root, provider_id, capability, entry, command, base_ref, profile, *, uses_base_ref: bool) -> dict[str, Any]` validating profile eligibility, `closure_is_clean`, tracked `HEAD:./<path>` closure trees, cache record existence, stored artifact presence in cache storage, and non-restored `required_outputs` presence in `repo_root` under `LOCK_SH` without writing any file into `repo_root` and **without executing `key_commands` subprocesses**: when `_paths(entry, "key_commands")` is non-empty, return `{"would_hit": False, "reason": <reason>, "head_sha": "", "duration": 0.0}` if any deterministic git/record/output precheck already misses, or `{"would_hit": None, "reason": "key_commands_unprobed", "head_sha": str(rec.get("head_sha") or ""), "duration": float(rec.get("duration") or 0.0)}` when prechecks pass; when `key_commands` is empty, compute the exact SHA-256 key and return `{"would_hit": True, "reason": "hit", "head_sha": ..., "duration": ...}` or `{"would_hit": False, "reason": <reason>, "head_sha": "", "duration": 0.0}`.
- **Source (`tests/test_g4t_capability_cache.py`, `L686-L690`)**:
  - In `test_g4t_ec_10_malformed_capability_cache_is_rejected_by_every_validator()`, add `"required_outputs"` (1 line) to the expected `set(entry_schema["properties"])` set literal (`{"closure", "artifacts", "required_outputs", "key_commands"}`) while leaving all other assertions in `tests/test_g4t_capability_cache.py` unchanged.

## Definition of Done

- [x] `CAPABILITY_CACHE_KEYS`, `_validate_capability_cache()`, and all 6 `*-quality.schema.json` schemas accept safe `required_outputs` and reject path traversal/globs, while `check-quality.schema.json` and `validate_registry()` validate optional `base_ref` (V2) — exit 0, 5 passed
- [x] `_capability_cache._output_exists()`, `lookup()`, `store()`, and read-only `peek()` enforce file and non-empty directory `required_outputs` across linked git worktrees with zero partial writes on miss and pass the `.devtool/state/` live-store sentinel (V2) — exit 0, 5 passed
- [x] `read_kit_provenance()` surfaces `d3nexus@<version>` and relative schema path on non-`PASS` validator and contract CLI outputs without altering `PASS` outputs (V2) — exit 0, 5 passed
- [x] Existing capability cache and contract validator regression suites pass without regressions (V3) — exit 0, 116 passed, 10 subtests passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across Allowed files (V4) — exit 0, 0 issues in 5 source files
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qgcch-task-01.xml` (V5) — exit 0, 5 passed, 5/5 BDD covered

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [quality_gate_cache_coverage_and_host_load.md](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)
- Rollback: Revert `_capability_cache.py`, `_provider_manifest_common.py`, `validate_quality_contract.py`, `check-quality.schema.json`, the 6 `*-quality.schema.json` files, and `tests/test_g4t_capability_cache.py`; delete `tests/test_qgcch_cache_and_contract_provenance_integration.py`.

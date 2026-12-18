---
id: "task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit"
status: "backlog"
priority: "high"
assignee: null
epic: "account_safety_doc_linter_and_shared_contracts"
dueDate: null
created: "2026-12-18T10:55:00+07:00"
modified: "2026-12-18T10:55:00+07:00"
completedAt: null
labels: ["contract", "architecture", "feature"]
order: "a03"
review_tier: "full"
---

# Task 03: Add Committed-Hub Symlink-Safe Guard, PENDING_RFCS Split, Bounded git ls-files Scan, and Tiered Watermark-Pin Detection in sync_contracts.py

Epic: [account_safety_doc_linter_and_shared_contracts](../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)

## Requirement Analysis

Harden shared-contract watermark reproducibility, status reporting, scan latency, and watermark-pin detection in `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`Obs 2211, 2224, 2358, 2075, 2437`; `LCD-3`):

1. **Satellite symlink dereferencing, uncommitted-Hub `ack` gate & commit-reproducibility warnings (`Obs 2211`, `LCD-3`)**: Add `--allow-uncommitted-hub` to `ack`, `inspect_hub_git_state(contract_dir: Path)`, and `check_hub_commit_reproducibility(contract_dir: Path, dom_data: dict[str, Any], live_hashes: dict[str, str]) -> list[str]`. Dereference `resolved_dir = contract_dir.resolve()` first, resolve `hub_toplevel = Path(git -C <resolved_dir> rev-parse --show-toplevel).resolve()`, and compute Hub-toplevel-relative paths `(resolved_dir / fn).resolve().relative_to(hub_toplevel).as_posix()`. Fail closed (`exit 1`, `ERROR: UNCOMMITTED_HUB_CONTRACTS`) in `cmd_ack` when `in_git` and Hub canonical files are uncommitted or `head_sha is None` unless `--allow-uncommitted-hub` (recording `hub_commit_sha = "uncommitted"`), emit `WARNING: UNREPRODUCIBLE_HUB_PROOF` in `cmd_check` and `cmd_diff_check` when `git -C <hub_toplevel> show <recorded_sha>:<repo_rel_path>` mismatches `file_hashes`, and commit the git-backed Hub edit at `L1026` of `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`test_cdg_ec_05`).
2. **Separate `PENDING_RFCS` from `DRIFT_DETECTED` (`Obs 2224`)**: In `evaluate_domain_sync`, `cmd_check`, and `cmd_brief`, split `has_contract_drift` from `has_pending_rfcs`, emitting `sync_status` in `{"IN_SYNC", "PENDING_RFCS", "DRIFT_DETECTED"}`, `"files_in_sync": not has_contract_drift`, `"pending_rfc_count": len(pending_rfcs)`, and `--strict` `"strict_failure_reason"` (`"contract_drift"` vs `"pending_rfcs"`, keeping `--strict` exit `1` on either).
3. **Bounded `git ls-files -z` `2 MiB` codebase scan & `#2437` `unknown -> concrete` parity (`Obs 2358, 2437`)**: Expand `EXCLUDED_DIRS`, set `MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024`, add `_iter_scannable_source_files(repo_root)` using `git -C <repo_root> ls-files -z --cached --others --exclude-standard` (`timeout=10`, bounded `os.walk` fallback outside git), short-circuit `scan_target_codebase` losslessly once all target `endpoints`, `headers`, and `payload_keys` are found, and add an explicit `#2437` `unknown -> concrete` regression test under `--ignore-unacked-out-of-scope`.
4. **Tiered watermark-pinning test detection on `ack` (`Obs 2075`, `LCD-3`)**: Add `--fail-on-pinned-tests` to `ack` and `detect_watermark_pinning_tests(...)` filtering synthetic 40-hex fixtures (`_is_synthetic_hex_sha`: `"a" * 40`, `"0" * 40`, `deadbeef`, repeating patterns) and isolated `tmp_path` mock schema tests, classifying replaced `prev_hub_sha`/`prev_snapshot_id` or `.agents/contract_sync.json` readers as `confidence="high"` and unbound heuristic allow-lists as `confidence="advisory"`, warning on `stderr`, and exiting `1` under `--fail-on-pinned-tests` strictly when `>= 1` `confidence="high"` pin exists.

## Files

Allowed files:
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (amend) — Obs 2211 commits the git-backed Hub edit at L1026 in test_cdg_ec_05 before Satellite runs ack without --allow-uncommitted-hub
- `tests/test_asdl_sync_contracts_integration.py` (new)

Read-only context:
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `tests/test_ohk_cmr_and_contracts.py`
- `tests/test_v142_review_contracts_and_title.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Resolving `contract_dir.resolve()` to `hub_toplevel` before `git status` and `git show <sha>:<repo_rel_path>` (`LCD-3`) ensures Satellite relative `shared-contracts` symlinks check the real Hub git repository with valid Hub-toplevel-relative paths (`shared-contracts/<domain>/api_contract.md` rather than bare `api_contract.md`).
- Verified `scan_target_codebase` (`sync_contracts.py:944-997`) returns binary `FOUND_IN_CODE` / `MISSING_IN_CODE` set membership only, making early exit when all targets are matched 100% lossless.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`2569` lines): `EXCLUDED_DIRS` (`L53-L65`), `scan_target_codebase` (`L930-L998`), `evaluate_domain_sync` (`L1238-L1265`), `cmd_check` (`L1375-L1475`), `cmd_brief` (`L1510-L1568`), `cmd_ack` (`L1580-L1675`), `cmd_diff_check` (`L2325-L2410`), `build_parser` (`L2520-L2545`), and new `MAX_SCAN_FILE_BYTES`, `_iter_scannable_source_files`, `inspect_hub_git_state`, `check_hub_commit_reproducibility`, `_is_synthetic_hex_sha`, and `detect_watermark_pinning_tests`.
  - `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`1655` lines): `test_cdg_ec_05` (`L1020-L1035`).
- **Downstream Callers**: `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, `tests/test_ohk_cmr_and_contracts.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_phase3_watchdog_se12_and_c7.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `inspect_hub_git_state`, `check_hub_commit_reproducibility`, `evaluate_domain_sync`, `_iter_scannable_source_files`, `_is_synthetic_hex_sha`, and `detect_watermark_pinning_tests`.

### BDD SCENARIOS

Covers: ASDL-HP-03, ASDL-EC-03, ASDL-ST-03, ASDL-AR-03, ASDL-FR-03

```gherkin
Scenario: [ASDL-HP-03] [Tier C - Integration] sync_contracts separates PENDING_RFCS from DRIFT_DETECTED when canonical files match the watermark while keeping --strict non-zero with strict_failure_reason
Given a temporary Satellite workspace whose canonical "api_contract.md", "architecture_and_flow.md", and "gaps_and_rfcs.md" hashes match ".agents/contract_sync.json" while "gaps_and_rfcs.md" still contains one unacknowledged open entry "RFC-042"
When "sync_contracts.py check --json", "sync_contracts.py check --strict --json", and "sync_contracts.py brief" execute, and then "api_contract.md" is modified without "ack" and "sync_contracts.py check --strict --json" runs again
Then the watermark-matched "check --json" exits 0 with "status == 'PENDING_RFCS'", "files_in_sync == True", "has_drift == False", and "pending_rfc_count == 1", "check --strict --json" exits 1 with "strict_failure_reason == 'pending_rfcs'", "brief" renders "PENDING_RFCS", and modifying "api_contract.md" transitions "status" to "'DRIFT_DETECTED'" with "files_in_sync == False" and "strict_failure_reason == 'contract_drift'"

Scenario: [ASDL-EC-03] [Tier C - Integration] sync_contracts scan_target_codebase bounds git ls-files -z scans to 2 MiB skipping .gitignore-excluded .venv and data trees while preserving #2437 unknown-to-concrete field parity
Given a temporary git Satellite repository whose ".gitignore" excludes ".venv/" and "data/" (containing synthetic "> 3 MiB" and poison token files that would match "/v1/poison" if read) alongside tracked "src/client.py" referencing "/v1/sync" and an untracked "> 2.5 MiB" oversized "src/huge_generated.py" containing "/v1/oversized", plus a Hub "api_contract.md" evolving a JSON response field from "null" ("unknown") to "\" concrete \"" ("string") outside acknowledged scope
When "sync_contracts.scan_target_codebase()" runs on the git repository (and on a non-git "tmp_path" copy) and "sync_contracts.py check --ignore-unacked-out-of-scope" evaluates the "unknown -> string" transition
Then "scan_target_codebase()" completes in "< 1.5s", marks "/v1/sync" as "'FOUND_IN_CODE'", marks both "/v1/poison" (in ".venv/" / "data/") and "/v1/oversized" ("> 2 MiB") as "'MISSING_IN_CODE'" across git and non-git fallback paths, and "check --ignore-unacked-out-of-scope" exits 0 without flagging "unknown -> string" as a breaking type change

Scenario: [ASDL-ST-03] [Tier C - Integration] sync_contracts cmd_ack dereferences Satellite shared-contracts symlinks to Hub toplevel, blocks uncommitted Hub edits, and warns on unreproducible Hub commits in check and diff-check
Given a git Hub repository at "<tmp>/hub" with committed "shared-contracts/nexus/api_contract.md" and a git Satellite repository at "<tmp>/sat" where "<tmp>/sat/shared-contracts" is a relative symlink to "../hub/shared-contracts"
When "hub/shared-contracts/nexus/api_contract.md" is edited without committing and Satellite runs (1) "sync_contracts.py ack --domain nexus --epics E1", (2) "sync_contracts.py ack --domain nexus --epics E1 --allow-uncommitted-hub" followed by "sync_contracts.py check --json" and "sync_contracts.py diff-check", and (3) "git commit" in Hub followed by clean "sync_contracts.py ack --domain nexus --epics E1" and "sync_contracts.py check --json"
Then step (1) exits 1 printing "ERROR: UNCOMMITTED_HUB_CONTRACTS" without modifying ".agents/contract_sync.json", step (2) records "hub_commit_sha == 'uncommitted'" and emits "WARNING: UNREPRODUCIBLE_HUB_PROOF" in both "check" ("warnings" array) and "diff-check", and step (3) records the committed 40-hex Hub SHA and passes "check" and "diff-check" with 0 warnings using Hub-toplevel path "shared-contracts/nexus/api_contract.md"

Scenario: [ASDL-AR-03] [Tier C - Integration] sync_contracts detect_watermark_pinning_tests filters synthetic 40-hex fixtures and gates --fail-on-pinned-tests strictly on high-confidence live-repo pins
Given a Satellite git repository transitioning Hub watermark SHA from "prev_sha = '8f4b2c91e3d7056a1c4e9b2071d3f8a65c2e4190'" to "new_sha = '3c079eeb41a8d62f905c1e73b4a908d2f6e1c547'" containing: (1) "tests/test_mock_schema.py" using "'a' * 40", "'0' * 40", "'deadbeef' * 5", and "tmp_path / 'contract_sync.json'"; (2) "tests/test_advisory_allowlist.py" mentioning "\"hub_commit_sha\"" alongside an unrelated non-synthetic 40-hex SHA without ".agents/contract_sync.json" or "prev_sha"; and (3) "tests/test_live_pin.py" asserting "prev_sha" against ".agents/contract_sync.json"
When "sync_contracts.py ack --fail-on-pinned-tests" runs first with only (1) and (2) present, and then runs a second Hub SHA transition with (3) present (both with and without "--fail-on-pinned-tests")
Then with only (1) and (2) present, synthetic/tmp_path file (1) produces 0 matches, heuristic file (2) is reported as "confidence == 'advisory'", and "ack --fail-on-pinned-tests" exits 0; with live-pin file (3) present, file (3) is reported as "confidence == 'high'", default "ack" exits 0 with "WARNING: WATERMARK_PINNING_TESTS_DETECTED", and "ack --fail-on-pinned-tests" exits 1

Scenario: [ASDL-FR-03] [Tier C - Integration] sync_contracts cmd_ack bypasses git dirty checks on non-git scratch directories while failing closed on unborn-HEAD git Hub repositories unless --allow-uncommitted-hub is passed
Given (A) a non-git "tmp_path" workspace containing "shared-contracts/demo/" canonical contract files, and (B) a "git init" Hub repository with canonical contract files in "shared-contracts/demo/" but zero commits (unborn "HEAD")
When "sync_contracts.py ack --domain demo --epics E1" runs on workspace A, runs without "--allow-uncommitted-hub" on workspace B, and then runs with "--allow-uncommitted-hub" on workspace B
Then workspace A succeeds with exit 0 ("in_git == False"), workspace B without "--allow-uncommitted-hub" fails closed with exit 1 ("ERROR: UNCOMMITTED_HUB_CONTRACTS") leaving ".agents/contract_sync.json" unwritten, and workspace B with "--allow-uncommitted-hub" exits 0 recording "hub_commit_sha == 'uncommitted'"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_sync_contracts_integration.py::test_asdl_hp_03_pending_rfcs_separated_from_drift_detected` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_sync_contracts_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_ohk_cmr_and_contracts.py tests/test_v142_review_contracts_and_title.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/sync-shared-contracts/resources/scripts/sync_contracts.py skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_asdl_sync_contracts_integration.py && ruff format --check tests/test_asdl_sync_contracts_integration.py && mypy skills/sync-shared-contracts/resources/scripts/sync_contracts.py skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_asdl_sync_contracts_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/asdl-task-03.xml tests/test_asdl_sync_contracts_integration.py` | exit 0; results build/test-results/asdl-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `L53-L65`, `L930-L998`, `L1238-L1265`, `L1375-L1675`, `L2325-L2410`, `L2520-L2545`, `LCD-3`)**:
  - Add `--allow-uncommitted-hub` and `--fail-on-pinned-tests` boolean flags on the `ack` subparser (`L2525-L2536`).
  - Implement `inspect_hub_git_state(contract_dir: Path) -> dict[str, Any]`: resolve `resolved_dir = contract_dir.resolve()`; if `not resolved_dir.is_dir()` or `git -C <resolved_dir> rev-parse --is-inside-work-tree` != `"true"`, return `{"in_git": False, "hub_toplevel": None, "repo_rel_files": {}, "dirty_files": [], "head_sha": None}`. Otherwise resolve `hub_toplevel = Path(git -C <resolved_dir> rev-parse --show-toplevel).resolve()`, map each existing canonical file `fn` to `repo_rel = (resolved_dir / fn).resolve().relative_to(hub_toplevel).as_posix()`, query `git -C <hub_toplevel> status --porcelain --untracked-files=all -- <repo_rel_paths...>`, and query `git -C <hub_toplevel> rev-parse --verify HEAD` (`head_sha = None` if unborn).
  - In `cmd_ack` (`L1580-L1675`): run `hub_git = inspect_hub_git_state(contract_dir)` before `save_sync_state_atomic()`. When `hub_git["in_git"]` and (`hub_git["dirty_files"]` or `hub_git["head_sha"] is None`): fail closed (`return 1`) printing `ERROR: UNCOMMITTED_HUB_CONTRACTS: ...` to `sys.stderr` unless `args.allow_uncommitted_hub` (which sets `hub_commit = "uncommitted"` and warns on `sys.stderr`). When clean in git, record `hub_commit = hub_git["head_sha"]`.
  - Implement `check_hub_commit_reproducibility(contract_dir: Path, dom_data: dict[str, Any], live_hashes: dict[str, str]) -> list[str]` using `resolved_dir = contract_dir.resolve()`, `hub_toplevel`, and `git -C <hub_toplevel> show f"{recorded_sha}:{repo_rel_path}"` (comparing SHA-256 of blob bytes against `dom_data["file_hashes"][fn]`); surface `"WARNING: UNREPRODUCIBLE_HUB_PROOF: ..."` on `sys.stderr` and in JSON `"warnings": [...]` in `cmd_check` and `cmd_diff_check`.
  - In `evaluate_domain_sync` (`L1240-L1262`): compute `has_contract_drift` independent of `pending_rfcs`, `has_pending_rfcs = bool(pending_rfcs)`, and `sync_status = "DRIFT_DETECTED" if has_contract_drift else ("PENDING_RFCS" if has_pending_rfcs else "IN_SYNC")`; expose `files_in_sync`, `pending_rfc_count`, and `--strict` `strict_failure_reason` (`"contract_drift"` vs `"pending_rfcs"`) in `cmd_check` and pass `eval_res["sync_status"]` in `cmd_brief`.
  - Expand `EXCLUDED_DIRS` (`L53-L65`), set `MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024`, implement `_iter_scannable_source_files(repo_root: Path)` via `git -C <repo_root> ls-files -z --cached --others --exclude-standard` (`timeout=10`, bounded `os.walk` fallback outside git), and short-circuit `scan_target_codebase` once `len(found_endpoints) == len(endpoints) and len(found_headers) == len(headers) and len(found_keys) == len(payload_keys)`.
  - Implement `_is_synthetic_hex_sha(sha: str) -> bool` (`len(set(sha)) <= 3`, `sha == sha[:2] * 20`, `sha == sha[:4] * 10`, or placeholder prefixes `0123456789abcdef` / `deadbeef` / `cafebabe` / `a1b2c3d4e5f6`) and `detect_watermark_pinning_tests(...)` emitting `confidence="high"` vs `confidence="advisory"` matches; `--fail-on-pinned-tests` exits `1` strictly when `any(m["confidence"] == "high" for m in matches)`.
- **Source (`skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, `L1025-L1028`)**:
  - In `test_cdg_ec_05`, add `self._commit_all(self.repo_root, "Hub satellite sync")` immediately after `(self.hub_domain / "api_contract.md").write_text(...)` so the git-backed Hub edit is committed before `sat_dir` invokes `ack`.

## Definition of Done

- [ ] `cmd_ack` dereferences Satellite `shared-contracts` symlinks to `hub_toplevel`, fails closed (`exit 1`) on uncommitted Hub canonical files unless `--allow-uncommitted-hub`, and `cmd_check` / `cmd_diff_check` emit `WARNING: UNREPRODUCIBLE_HUB_PROOF` when recorded Hub commits do not reproduce acknowledged file hashes (V2, V3)
- [ ] `evaluate_domain_sync`, `cmd_check`, and `cmd_brief` separate `PENDING_RFCS` (`files_in_sync == True`, `strict_failure_reason == "pending_rfcs"`) from `DRIFT_DETECTED` (`strict_failure_reason == "contract_drift"`) while keeping `--strict` non-zero (V2, V3)
- [ ] `_iter_scannable_source_files` and `scan_target_codebase` use `git ls-files -z` + `2 MiB` cap + lossless early exit, `detect_watermark_pinning_tests` separates `confidence="high"` from `confidence="advisory"` while filtering synthetic 40-hex fixtures, and `#2437` `unknown -> concrete` parity passes (V2, V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/asdl-task-03.xml` (V5)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/account_safety_doc_linter_and_shared_contracts/task_01_account_block_safety_and_visual_companion.md).

## References & Rollback

- Reference HLD: [account_safety_doc_linter_and_shared_contracts.md](../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)
- Rollback: Revert `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` and `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`; delete `tests/test_asdl_sync_contracts_integration.py`.

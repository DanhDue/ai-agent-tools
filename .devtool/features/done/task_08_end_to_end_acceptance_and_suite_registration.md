---
id: "task_08_end_to_end_acceptance_and_suite_registration"
status: "done"
priority: "high"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T22:15:48Z"
completedAt: "2026-12-15T22:15:48Z"
labels: ["acceptance", "quality_gate"]
order: "a08"
review_tier: "full"
---

# Task 08: End-to-End Acceptance Suite and Section 49 Registration in scripts/verify.sh

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

Each Wave 1 task verifies its own subsystem in isolation. This final Wave 2 task proves cross-component end-to-end interoperability across nested `proof_keep_globs`, untracked `build/quality/` review admission, critic metadata Gate 4 rebinding, mixed-timezone read-only gate-ledger consistency, updated documentation contracts (`gate4-speed-guide.md` and `CHANGELOG.md`), preservation of Epic B's `task_04_drop_design_critic_fold_into_principal_review.md` backlog card, and combined adversarial fault rejection. It also registers all seven `tests/test_vlh_*.py` suites in Section 49 of `scripts/verify.sh` (a `load_bearing_path` of `.agents/config/charter.json`, requiring `review_tier: "full"` per `R10`).

## Files

Allowed files:
- `scripts/verify.sh`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_vlh_e2e_acceptance.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/proof_revert.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/resume_context.py`
- `scripts/back_pressure.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/quality_check/references/gate4-speed-guide.md`
- `CHANGELOG.md`
- `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`
- `tests/test_pcb_e2e_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `scripts/verify.sh` is the only non-test file modified by this task, so `V1` (`test_vlh_hp_07_all_seven_vlh_suites_registered_in_verify_sh`) fails before Section 49 is added (and when `scripts/verify.sh` is reverted during `d3nexus prove-tests`) and passes at `HEAD` (`PROVEN`).
- Notice `test_vlh_e2e_acceptance.py` runs `bash scripts/verify.sh --static-only --quiet` (NOT full `verify.sh`), so it completes in ~2 seconds and triggers zero `LCD-3` warnings.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (771 lines): `SUITES` list after `# 48. Project Charter and Back-Pressure suites` (`L680-L692`); add `# 49. Verification and Gate Ledger Hardening suites`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (3055 lines): `_is_clean_check_exempt` (`L1176-L1205`), `_check_clean_working_tree` (`L1206-L1235`).
  - `tests/test_vlh_e2e_acceptance.py` (new): end-to-end acceptance tests for `VLH-HP-07`, `VLH-EC-07`, `VLH-ST-04`, `VLH-AR-04`, `VLH-AR-05`, and `VLH-FR-05`.
- **Downstream Callers**: `bash scripts/verify.sh` (`--static-only`, `--suites-only`, `--full`, `--quiet`) and `.agents/quality/python-quality.json` Gate 4 `test` / `architecture` capabilities.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: all 7 `tests/test_vlh_*.py` suites registered under Section `"49"` and all 28 epic BDD scenarios passing in `build/test-results/verification-and-ledger-hardening.xml`.

### BDD SCENARIOS

Covers: VLH-HP-07, VLH-EC-07, VLH-ST-04, VLH-AR-04, VLH-AR-05, VLH-FR-05

```gherkin
Scenario: [VLH-HP-07] [Tier C - Integration] All seven VLH test suites are registered in Section 49 of scripts/verify.sh and static verification passes
Given the kit repository's "scripts/verify.sh" and the seven test files "tests/test_vlh_proof_keep_globs_integration.py", "tests/test_vlh_review_dirty_check_integration.py", "tests/test_vlh_rust_report_docs_integration.py", "tests/test_vlh_gate_ledger_utc_integration.py", "tests/test_vlh_host_gate_and_contract_warn_integration.py", "tests/test_vlh_rebind_critic_metadata_integration.py" and "tests/test_vlh_e2e_acceptance.py"
When "scripts/verify.sh" is parsed and "bash scripts/verify.sh --static-only --quiet" runs
Then every one of the seven suite paths appears exactly once in "SUITES" under section "49" with runner "pytest"
And "bash scripts/verify.sh --static-only --quiet" exits with code 0 and stdout contains "PASS — safe to publish"

Scenario: [VLH-EC-07] [Tier C - Integration] Cross-component pipeline keeps nested manifests on revert, admits untracked build/quality receipts, and rebinds critic_measurement.md
Given a git repository with no ".gitignore", a modified "android/gradle/libs.versions.toml" and "src/feature.py" since "develop", and a certified Gate 4 receipt in untracked "build/quality/gate4_receipt.json"
When "proof_revert.compute_revert_set" runs against "develop", "run_external_review.blocking_changes" runs on the working tree, and a new commit adding ".devtool/epic/demo/critic_measurement.md" is rebound with "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop"
Then "android/gradle/libs.versions.toml" is in "kept_paths" while "src/feature.py" is in "revert_paths"
And "blocking_changes" returns []
And "--rebind-if-code-unchanged" exits with code 0 and sets "rebound" to true

Scenario: [VLH-ST-04] [Tier C - Integration] End-to-end gate ledger lifecycle across approval, +07:00 revocation, and read-only query keeps all three readers consistent
Given a git repository where Gate 4 for epic "alpha" (HLD Status "Packaged") is approved at "2026-12-15T10:00:00Z" in ".devtool/GATE_LEDGER.md"
And a later revocation entry for "alpha" Gate 4 at "2026-12-15T17:00:01+07:00" is recorded in ".devtool/state/gate_ledger.jsonl"
And ".devtool" and ".devtool/state" are chmodded read-only (0o555 / 0o444)
When "resume_context.py --check-gate 4 --epic alpha", "back_pressure.py --epic demo", and "check_tasks.parse_gate_ledger_entries" run
Then "resume_context.py --check-gate 4 --epic alpha" exits with code 1 (revoked) without PermissionError
And "back_pressure.py --epic demo" exits with code 0 and prints "awaiting=0" and "epics=none"
And the final Gate 4 row for "alpha" in "check_tasks.parse_gate_ledger_entries" has status "REVOKED"

Scenario: [VLH-AR-04] [Tier C - Integration] Updated gate4-speed-guide.md and CHANGELOG.md pass document linting and state per-signal host-gate and nested keep-glob contracts
Given "skills/quality_check/references/gate4-speed-guide.md" and "CHANGELOG.md"
When "check_document.py" runs on both files and their text is inspected
Then "check_document.py" exits with code 0
And "gate4-speed-guide.md" documents that under "VERIFY_SH_ACTIVE=1" or pytest each of "D3NEXUS_HOST_LOAD_MAX" and "D3NEXUS_HOST_MEMORY_GATE" remains off unless that specific variable is set explicitly
And "CHANGELOG.md" mentions "**/.cargo/config.toml", "**/gradle/**", and "**/*.xcodeproj/**"

Scenario: [VLH-AR-05] [Tier C - Integration] Epic B backlog card task_04_drop_design_critic_fold_into_principal_review.md remains preserved in .devtool/features/
Given ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md"
When its YAML frontmatter is parsed
Then the file exists at ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md"
And its frontmatter has "status" equal to "backlog" and "epic" equal to "project_charter_backpressure_followups"

Scenario: [VLH-FR-05] [Tier C - Integration] Combined fault guard rejects corrupt timestamps, rogue build files, and mixed contract rebind attempts simultaneously
Given a scratch git repository with the oss charter, an un-ignored "build/dist/bundle.js" alongside "build/quality/gate4_receipt.json", a corrupt Gate 4 timestamp in ".devtool/state/gate_ledger.jsonl", and a commit touching ".devtool/epic/demo/bdd_scenarios.md" after certification
When "run_external_review.blocking_changes", "scripts/back_pressure.py --epic demo", and "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" each run
Then "blocking_changes" returns ["?? build/dist/bundle.js"]
And "scripts/back_pressure.py --epic demo" exits with code 2 and prints "status=stop"
And "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" exits with code 1 and prints "REBIND_INELIGIBLE"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_e2e_acceptance.py::test_vlh_hp_07_all_seven_vlh_suites_registered_in_verify_sh` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_e2e_acceptance.py tests/test_vint_e2e_acceptance.py tests/test_gfhs_fast_path_and_runner.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vlh_e2e_acceptance.py && ruff format --check tests/test_vlh_e2e_acceptance.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vlh_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md --tasks .devtool/epic/verification_and_ledger_hardening/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/verification-and-ledger-hardening.xml tests/test_vlh_proof_keep_globs_integration.py tests/test_vlh_review_dirty_check_integration.py tests/test_vlh_rust_report_docs_integration.py tests/test_vlh_gate_ledger_utc_integration.py tests/test_vlh_host_gate_and_contract_warn_integration.py tests/test_vlh_rebind_critic_metadata_integration.py tests/test_vlh_e2e_acceptance.py` | exit 0; results build/test-results/verification-and-ledger-hardening.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`, `SUITES`, L680-L692)**: directly below `# 48. Project Charter and Back-Pressure suites`, add `# 49. Verification and Gate Ledger Hardening suites` and seven tuples `("49", "pytest", "<suite_path>", 20, False),` in this exact order:
  1. `tests/test_vlh_proof_keep_globs_integration.py`
  2. `tests/test_vlh_review_dirty_check_integration.py`
  3. `tests/test_vlh_rust_report_docs_integration.py`
  4. `tests/test_vlh_gate_ledger_utc_integration.py`
  5. `tests/test_vlh_host_gate_and_contract_warn_integration.py`
  6. `tests/test_vlh_rebind_critic_metadata_integration.py`
  7. `tests/test_vlh_e2e_acceptance.py`
- **Permission cleanup in `VLH-ST-04`**: restore `0o755` / `0o644` permissions inside a `finally:` block after running the read-only assertions so `tmp_path` cleans up reliably.
- **New contract — `verify_polyglot_registry._is_clean_check_exempt(rel_path: str)` (`SE-06`)**: normalize `clean = _normalize_repo_rel_path(rel_path.replace("\\", "/")).rstrip("/")`; return `True` when `clean in ("build/quality", "build/reviews", ".devtool/logs")` or `clean.startswith(("build/quality/", "build/reviews/", ".devtool/logs/"))` before falling through to `_bookkeeping_paths.is_bookkeeping_path`, so `--mark-gate4-complete` and `--rebind-if-code-unchanged` accept untracked `build/quality/`, `build/reviews/`, and `.devtool/logs/` artifacts in repositories without `.gitignore` while continuing to reject any non-exempt untracked file under `build/` (such as `build/dist/bundle.js` or `build/rogue.txt`).

## Definition of Done

- [x] All seven `tests/test_vlh_*.py` suites are registered once under Section `"49"` in `scripts/verify.sh` and `bash scripts/verify.sh --static-only --quiet` passes (V2, V4) — exit 0, 20 passed (V2), static verify PASS (V4)
- [x] End-to-end cross-component pipelines for nested `proof_keep_globs`, untracked `build/quality/` admission, critic metadata rebinding, read-only mixed-TZ gate ledger queries, doc contracts, Epic B `task_04` preservation, and combined fault guards all pass (V2) — exit 0, 20 passed
- [x] Prior end-to-end acceptance suites (`test_pcb_e2e_acceptance.py`, `test_vint_e2e_acceptance.py`) pass unchanged (V3) — exit 0, 16 passed
- [x] Lint, format, type, BDD traceability plan (`28/28`), and static `verify.sh` checks pass (V4) — exit 0, ruff/mypy/28/28 BDD/static verify PASS
- [x] All 28 epic scenarios across the seven `tests/test_vlh_*.py` suites pass and emit `build/test-results/verification-and-ledger-hardening.xml` (V5) — exit 0, 126 passed, 28/28 BDD covered

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/verification_and_ledger_hardening/task_01_keep_globs_match_nested_build_files.md), [Task 02](../../epic/verification_and_ledger_hardening/task_02_review_dirty_check_untracked_build_dir.md), [Task 03](../../epic/verification_and_ledger_hardening/task_03_rust_measurement_report_wording.md), [Task 05](../../epic/verification_and_ledger_hardening/task_05_utc_timestamp_sorting_in_ledger_readers.md), [Task 06](../../epic/verification_and_ledger_hardening/task_06_host_memory_gate_env_isolation_in_verify_sh.md), and [Task 07](../../epic/verification_and_ledger_hardening/task_07_rebind_allow_critic_measurement_metadata.md).

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `scripts/verify.sh` and `skills/quality_check/resources/scripts/verify_polyglot_registry.py`; delete `tests/test_vlh_e2e_acceptance.py`.

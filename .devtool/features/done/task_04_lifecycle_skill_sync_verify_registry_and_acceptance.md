---
id: "task_04_lifecycle_skill_sync_verify_registry_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T09:27:04Z"
completedAt: "2026-11-28T09:27:04Z"
labels: ["documentation", "governance", "acceptance", "quality"]
order: "a04"
review_tier: "full"
---

# Task 04: Lifecycle Skill Synchronization, Verify Registry Section 28, and End-to-End Acceptance

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Synchronize `skills/quality_check/SKILL.md`, `skills/dev-implementation/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/cross-model-review/references/review-triage.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/dev-lifecycle/SKILL.md`, `skills/dev-lifecycle/references/governance-checklists.md`, `skills/dev-lifecycle/references/orchestration-roles.md`, and `rules/CRITICAL_RULES.md` to document `_host_heavy_semaphore.py`, `host_heavy_concurrency`, `heavy_capabilities`, `--rebind-if-code-unchanged` (the eligible receipt-rebind exception across both interactive and autonomous flows), and tier-consistent `noop` Stage 4 receipt reuse while removing contradictory intermediate Gate 4 / unconditional `Test All` sentences (`#0021`, `#2028`); format `tests/test_check_tasks_server.py` (`[SE-02]`) so workspace `ruff format --check` passes cleanly; register all four `tests/test_gfhs_*.py` suites under Section 28 of `scripts/verify.sh`; and add `tests/test_gfhs_end_to_end_acceptance.py` validating caps, reachability, governance/lifecycle document contracts, and personal-path confidentiality.

## Files

Allowed files:
- `skills/quality_check/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `skills/cross-model-review/references/review-triage.md`
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `rules/CRITICAL_RULES.md`
- `scripts/verify.sh`
- `tests/test_check_tasks_server.py`
- `tests/test_gfhs_end_to_end_acceptance.py` (new)

Read-only context:
- `.devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md`
- `.devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md`
- `scripts/test_lifecycle_document_contract.py`
- `tests/test_fpg_governance_text.py`
- `tests/test_trc_reviewer_briefs_and_governance.py`
- `tests/test_tto_docs_and_slimming.py`
- `tests/test_plq_end_to_end_acceptance.py`
- `tests/test_slqr_end_to_end_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:doc_quality_check`, and `d3nexus:quality_check`.
- `scripts/verify.sh` §8 requires every supporting file under `skills/` (including `_host_heavy_semaphore.py`) to be referenced by at least one tracked text file; documenting `_host_heavy_semaphore.py`, `host_heavy_concurrency`, and `--rebind-if-code-unchanged` concisely in `skills/quality_check/SKILL.md` satisfies §8 reachability cleanly.
- Updating `rules/CRITICAL_RULES.md`, `governance-checklists.md`, `orchestration-roles.md`, and `review-triage.md` alongside the five `SKILL.md` files eliminates governance contradictions across interactive and autonomous modes while preserving every contract substring checked by `scripts/test_lifecycle_document_contract.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`, and `tests/test_trc_reviewer_briefs_and_governance.py`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/SKILL.md` (`L1-L220`): document `_host_heavy_semaphore.py` (`K=2` default via `host_heavy_concurrency` / `D3NEXUS_HEAVY_QUALITY_SLOTS`, `heavy_capabilities`, `D3NEXUS_HEAVY_SLOT_HELD_DIR`) and `--mark-gate4-complete` + `--rebind-if-code-unchanged` (`gate4_complete`, `verified_code_sha`, `code_tree_sha`, `base_sha`/`merge_base_sha`).
  - `skills/dev-implementation/SKILL.md` (`L244-L315`): instruct `gate4-verifier` to run `verify_polyglot_registry.py --mark-gate4-complete` once all Gate 4 checks pass, keep `"Gate 4 in full"` for rounds that modify code/test/BDD/task files, and specify the `< 2s` Code-Tree Equivalence Fast-Path (`--rebind-if-code-unchanged` + `run_external_review.py check` + `audit_epic.py`) when Cross-Model Review converges with only `REBIND_ALLOWED_METADATA_PATTERNS` (`review_results.md` / ledger / `docs/`) commits and `git status --porcelain -uall` is clean.
  - `skills/cross-model-review/SKILL.md` (`L87-L112`) and `skills/cross-model-review/references/review-triage.md` (`L27-L50`): remove the contradictory sub-bullet `3. After every fix a fresh gate4-verifier reruns Gate 4 in full.` (`L90`) so intermediate rounds run Tier 1 scoped checks only, and update `Final Convergence Gate` (`L102`) & `review-triage.md` (`L27, L50`) to authorize `--rebind-if-code-unchanged` when only allowed review/ledger/docs metadata changed since `verified_code_sha` on a `gate4_complete=true` receipt, running a fresh `gate4-verifier` in full when code, tests, or epic BDD/task contracts changed.
  - `skills/finishing-a-development-branch/SKILL.md` (`L47-L55`, `L196-L201`): replace `"The single full-repository Level 3 Test All run executes once in Step 5"` (`L50`) with tier-accurate wording (`verify-tier == noop` reuses valid `gate4_receipt.json` in `0s` when only archival `.devtool/`/`docs/` commits were added; `clean`/`conflicts` run Step 5 verification).
  - `skills/dev-lifecycle/SKILL.md` (`L24-L27`, `L115-L136`), `skills/dev-lifecycle/references/governance-checklists.md` (`L20-L34`), `skills/dev-lifecycle/references/orchestration-roles.md` (`L96`), and `rules/CRITICAL_RULES.md` (`L41`): replace `"verify by tier (Test All once)"` (`L26`), remove the duplicate intermediate `L28` `"After every fix, a fresh gate4-verifier reruns Gate 4 in full."` in `governance-checklists.md`, and explicitly define `--mark-gate4-complete` + the eligible `--rebind-if-code-unchanged` receipt-rebind exception in `CRITICAL_RULES.md:L41`, `governance-checklists.md:L22`, and `orchestration-roles.md:L96` (keeping `"Gate 4 in full"` for code/contract-modifying rounds, preserving `rules/CRITICAL_RULES.md` YAML frontmatter, and keeping `dev-lifecycle/SKILL.md <= 2500` words).
  - `scripts/verify.sh` (`L495-L510`): register all 4 `tests/test_gfhs_*.py` suites under Section `"28"` (`affects_doc_only=True` on `test_gfhs_end_to_end_acceptance.py`).
  - `tests/test_check_tasks_server.py` (`L685-L735`): run `ruff format tests/test_check_tasks_server.py` (`[SE-02]`) so workspace `ruff format --check` in `.agents/quality/python-quality.json` passes `0` diffs.
  - `tests/test_gfhs_end_to_end_acceptance.py` (new): acceptance suite covering `GFHS-HP-05` and `GFHS-AR-03`.
- **Downstream Callers**: `scripts/test_lifecycle_document_contract.py`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_fpg_english_only_text.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_slqr_end_to_end_acceptance.py`.
- **Cross-Platform Bridges**: None.
- **Target Coverage Threshold**: 100% pass across all 4 `GFHS` suites and `scripts/verify.sh`.

### BDD SCENARIOS

Covers: GFHS-HP-05, GFHS-AR-03

```gherkin
Scenario: [GFHS-HP-05] [Tier C - Integration] Lifecycle skills synchronize fast-path and noop rules, register verify.sh Section 28, and pass caps and reachability
Given updated skill documents ("quality_check", "dev-implementation", "cross-model-review", "finishing-a-development-branch", "dev-lifecycle") and "scripts/verify.sh"
When check_document.py, test_lifecycle_document_contract.py, word/byte cap assertions, verify.sh §8 reachability, and confidentiality scans execute
Then "_host_heavy_semaphore.py" is reachable from tracked documentation, contradictory "After every fix a fresh gate4-verifier reruns Gate 4 in full" prose is absent from cross-model-review/SKILL.md, dev-lifecycle/SKILL.md stays <= 2500 words, and all 4 GFHS test suites are registered under Section 28 of scripts/verify.sh

Scenario: [GFHS-AR-03] [Tier C - Integration] Tracked repository files contain zero personal path leaks and preserve all lifecycle and governance document contracts
Given all modified skill, rule, reference, schema, script, and test files in the repository
When scanned against PERSONAL_LEAK_PATTERNS ("/Users/<name>", "<profile_homes>/<name>", author handle), scripts/test_lifecycle_document_contract.py, tests/test_fpg_governance_text.py, and tests/test_trc_reviewer_briefs_and_governance.py
Then 0 personal-path matches are found and 100% of lifecycle and governance document contract assertions pass
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_end_to_end_acceptance.py::test_gfhs_hp_05_skills_sync_verify_section_28_and_caps` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/test_fpg_governance_text.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_fpg_english_only_text.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_check_tasks_server.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_check_tasks_server.py tests/test_gfhs_end_to_end_acceptance.py && ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_check_tasks_server.py tests/test_gfhs_end_to_end_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_check_tasks_server.py tests/test_gfhs_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/quality_check/SKILL.md skills/dev-implementation/SKILL.md skills/cross-model-review/SKILL.md skills/cross-model-review/references/review-triage.md skills/finishing-a-development-branch/SKILL.md skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/orchestration-roles.md rules/CRITICAL_RULES.md && bash scripts/verify.sh --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_semaphore_and_estimator.py tests/test_gfhs_vscode_settings_guard.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py --junitxml=build/test-results/gate4-fast-path-and-host-semaphore.xml` | exit 0; results build/test-results/gate4-fast-path-and-host-semaphore.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/test_lifecycle_document_contract.py` `L75-L141`, `L286-L292`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_plq_end_to_end_acceptance.py` `L299-L314`)**: `test_lmr_st_03_local_model_review_returns_to_gate_4` asserts `"Gate 4 in full"` appears in BOTH `skills/dev-implementation/SKILL.md` and `skills/dev-lifecycle/SKILL.md`! Keep `"Gate 4 in full"` in both files (and in `CRITICAL_RULES.md` / `governance-checklists.md` for rounds where code/test files changed, paired with the `--rebind-if-code-unchanged` fast-path exception when zero files outside `.devtool/` and `docs/` changed and `git status --porcelain -uall` is clean). Preserve YAML `---` frontmatter at line 1 of `rules/CRITICAL_RULES.md` (`verify.sh` §5b), preserve all Rule 11 tokens checked by `test_fpg_english_only_text.py`, preserve all tokens checked by `test_fpg_governance_text.py` and `test_trc_reviewer_briefs_and_governance.py`, and keep `dev-lifecycle/SKILL.md <= 2500` words and `dev-implementation/SKILL.md <= 4500` words with zero Mermaid/DOT fences.
- **New contract**:
  - Format `tests/test_check_tasks_server.py` via `ruff format` (`[SE-02]`) so workspace `ruff format --check` in `.agents/quality/python-quality.json` exits `0` during Gate 4 `verify_polyglot_registry.py --profile epic`.
  - Register all 4 suites in `scripts/verify.sh` under Section `"28"`:
    - `("28", "pytest", "tests/test_gfhs_semaphore_and_estimator.py", 20, False)`
    - `("28", "pytest", "tests/test_gfhs_vscode_settings_guard.py", 15, False)`
    - `("28", "pytest", "tests/test_gfhs_fast_path_and_runner.py", 25, False)`
    - `("28", "pytest", "tests/test_gfhs_end_to_end_acceptance.py", 20, True)`
  - Zero personal-path literals in `tests/test_gfhs_end_to_end_acceptance.py`: construct `PERSONAL_LEAK_PATTERNS` dynamically or using generic patterns without embedding real usernames or `/Users/<user>` literals in source.

## Definition of Done

- [x] `quality_check/SKILL.md`, `dev-implementation/SKILL.md`, `cross-model-review/SKILL.md`, `finishing-a-development-branch/SKILL.md`, and `dev-lifecycle/SKILL.md` synchronize fast-path, semaphore, and `noop` receipt-reuse rules while passing `check_document.py`, word limits, and `test_lifecycle_document_contract.py` (V2, V3, V4) — exit 0, 3 passed (V2), 78 pytest + 22 unittest passed (V3), 9 docs 0 findings, caps clean
- [x] `tests/test_check_tasks_server.py` is formatted cleanly with `ruff format` so workspace `ruff format --check` passes with 0 diffs (V3, V4) — exit 0, 107 files formatted, ruff check and mypy clean
- [x] `scripts/verify.sh` registers all 4 `tests/test_gfhs_*.py` suites under Section 28 and `bash scripts/verify.sh --quiet` exits `0` (V4) — exit 0, 118 test suites passed
- [x] All 2 assigned scenarios (`GFHS-HP-05`, `GFHS-AR-03`) and the full 20-scenario epic suite pass with JUnit XML written to `build/test-results/gate4-fast-path-and-host-semaphore.xml` (V2, V5) — exit 0, 32 passed, 20/20 BDD scenarios PASS

## Dependencies & Blockers

- Blocked by [Task 01](task_01_host_heavy_semaphore_schemas_and_wave_estimator.md), [Task 02](task_02_slot_window_title_and_review_vscode_restore.md), [Task 03](task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md)

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert modified `SKILL.md` files, `tests/test_check_tasks_server.py`, and `scripts/verify.sh`, and delete `tests/test_gfhs_end_to_end_acceptance.py`.

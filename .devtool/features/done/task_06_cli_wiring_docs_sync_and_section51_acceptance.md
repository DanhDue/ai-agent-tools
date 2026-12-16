---
id: "task_06_cli_wiring_docs_sync_and_section51_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:52:00+07:00"
modified: "2026-12-16T15:54:39Z"
completedAt: "2026-12-16T15:54:39Z"
labels: ["architecture", "contract", "cli"]
order: "a06"
review_tier: "full"
---

# Task 06: Wire bin/d3nexus Subcommands, Synchronize Documentation Within Budgets, and Register Section 51 Suites

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

With `_task_review_policy.py`, runner/worktree/`release.sh` hardening, `project_charter.py` CLI, `doctor.py`, and `tune_lifecycle.py` implemented in Tasks `01`–`05`, this final load-bearing integration task registers `"charter"`, `"doctor"`, and `"tune"` in alphabetical order inside `bin/d3nexus`, synchronizes skill/reference documentation and `CHANGELOG.md` within strict UTF-8 byte and word budgets (`SE-03`), registers all six `tests/test_lfwh_*.py` suites in Section `"51"` of `scripts/verify.sh`, and runs end-to-end CLI, static-architecture, stdlib-only, and fault-resilience acceptance checks.

## Files

Allowed files:
- `bin/d3nexus`
- `skills/dev-designer/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-lifecycle/references/project-charter.md`
- `skills/dev-config/SKILL.md`
- `skills/check-tasks/SKILL.md`
- `README.md`
- `CHANGELOG.md`
- `scripts/verify.sh`
- `tests/test_lfwh_e2e_acceptance.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `rules/CRITICAL_RULES.md`
- `skills/dev-lifecycle/SKILL.md`
- `scripts/_task_review_policy.py`
- `scripts/project_charter.py`
- `scripts/doctor.py`
- `scripts/tune_lifecycle.py`
- `tests/test_vint_prove_reuse_and_faults_integration.py`
- `tests/test_tto_docs_and_slimming.py`
- `scripts/test_lifecycle_document_contract.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Registering `"charter"`, `"doctor"`, and `"tune"` alphabetically in `bin/d3nexus` satisfies `tests/test_vint_prove_reuse_and_faults_integration.py:831` (`assert names == sorted(names)`) while making all three Factory operational commands portable across worktrees and consumer repositories.
- Scoping prose updates to `dev-designer/SKILL.md` (trimming the two extra labels `, \`acceptance\`, \`quality_gate\`` at `L49`), `orchestration-roles.md`, `project-charter.md`, `dev-config/SKILL.md`, `check-tasks/SKILL.md`, `README.md`, and `CHANGELOG.md` (`SE-03`) keeps `rules/CRITICAL_RULES.md` (`<= 8192` bytes) and `skills/dev-lifecycle/SKILL.md` (`<= 2500` words) untouched and well inside every budget gate.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `bin/d3nexus` (`84` lines): `SUBCOMMANDS` (`L13-L43`).
  - `skills/dev-designer/SKILL.md` (`105` lines): `L49` selective `task-reviewer` gating labels and `review_tier` enum (`"full"`, `"standard"`, `"skip"`).
  - `skills/dev-lifecycle/references/orchestration-roles.md` (`111` lines): `L71` `review_tier` values (`"full"`, `"standard"`, `"skip"`) and `L84` `is_production_path` module counting note.
  - `skills/dev-lifecycle/references/project-charter.md` (`270` lines): document `d3nexus charter show|validate|init`, `d3nexus doctor`, and `d3nexus tune`.
  - `skills/dev-config/SKILL.md` (`350` lines): document `quota-check` `resets` (`5h`, `7d`) fields.
  - `skills/check-tasks/SKILL.md` (`60` lines): document `Charter: tier=... | Back-Pressure: ...` single-repo card output.
  - `README.md` (`429` lines): command reference (`L230-L290`) adding `d3nexus charter`, `d3nexus doctor`, `d3nexus tune`, and `scripts/release.sh --local-only`.
  - `CHANGELOG.md` (`1880` lines): `## [Unreleased]` (`L8-L55`) adding `lean_factory_workflow_hardening` bullets.
  - `scripts/verify.sh` (`789` lines): `SUITES` list (`L702-L711`), adding Section `"51"` with all six `tests/test_lfwh_*.py` suites.
- **Downstream Callers**: `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_tto_docs_and_slimming.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_pcb_docs_contract_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of Section `"51"` suites registered and passing; `0` findings in `check_document.py` and `verify.sh --static-only`.

### BDD SCENARIOS

Covers: LFWH-HP-06, LFWH-EC-06, LFWH-AR-04, LFWH-FR-04

```gherkin
Scenario: [LFWH-HP-06] [Tier C - Integration] bin/d3nexus dispatches charter, doctor, and tune subcommands in alphabetical registry order and Section 51 suites register in scripts/verify.sh
Given the kit checkout with "bin/d3nexus" and "scripts/verify.sh"
When "./bin/d3nexus --help", "./bin/d3nexus charter show --json", "./bin/d3nexus doctor --base main --json", and "./bin/d3nexus tune --epics 3 --json" run against an isolated temp repository
Then "SUBCOMMANDS" keys in "bin/d3nexus" are strictly sorted alphabetically and include "charter", "doctor", and "tune"
And all three CLI subcommands exit with code 0 and valid JSON payloads, and Section "51" of "scripts/verify.sh" lists all six "tests/test_lfwh_*.py" integration suites

Scenario: [LFWH-EC-06] [Tier C - Integration] Synchronized skill and reference documentation stays strictly within UTF-8 byte and word budgets
Given the updated skill and reference files in the kit repository
When document lint, link resolution, and word/byte budget assertions run across "rules/CRITICAL_RULES.md", "skills/dev-designer/SKILL.md", "skills/dev-lifecycle/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/dev-lifecycle/references/project-charter.md", "skills/dev-config/SKILL.md", "skills/check-tasks/SKILL.md", and "README.md"
Then "rules/CRITICAL_RULES.md" is <= 8192 bytes, "skills/dev-designer/SKILL.md" is <= 22528 bytes, "skills/dev-lifecycle/SKILL.md" is <= 2500 words, "dev-designer/SKILL.md" lists the canonical 4 high-risk labels, and "check_document.py" reports 0 findings

Scenario: [LFWH-AR-04] [Tier C - Integration] All new CLI modules use Python standard library only and pass static architecture and reachability gates
Given "scripts/_task_review_policy.py", "scripts/project_charter.py", "scripts/doctor.py", "scripts/tune_lifecycle.py", and "bin/d3nexus"
When AST import inspection and "bash scripts/verify.sh --static-only --quiet" (with "VERIFY_SH_ACTIVE=1") execute
Then none of the modules imports third-party packages outside Python's standard library and kit siblings, and static verification exits with code 0

Scenario: [LFWH-FR-04] [Tier C - Integration] doctor, charter, and tune reject invalid CLI flags cleanly with exit code 2 without tracebacks
Given invalid invocations "d3nexus doctor --base ''", "d3nexus charter init --max-awaiting 0", and "d3nexus tune --epics 0"
When each command runs as a subprocess
Then each command exits with code 2 and prints a concise error message to stderr with zero unhandled Python tracebacks
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_e2e_acceptance.py::test_lfwh_hp_06_d3nexus_cli_dispatches_charter_doctor_tune_and_registers_section_51` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_reuse_and_faults_integration.py tests/test_tto_docs_and_slimming.py scripts/test_lifecycle_document_contract.py tests/test_pcb_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_lfwh_e2e_acceptance.py && ruff format --check tests/test_lfwh_e2e_acceptance.py && mypy tests/test_lfwh_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-designer/SKILL.md skills/dev-lifecycle/references/orchestration-roles.md skills/dev-lifecycle/references/project-charter.md skills/dev-config/SKILL.md skills/check-tasks/SKILL.md README.md CHANGELOG.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md --tasks .devtool/epic/lean_factory_workflow_hardening/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lean-factory-workflow-hardening.xml tests/test_lfwh_task_review_policy_integration.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_lfwh_doctor_integration.py tests/test_lfwh_tune_integration.py tests/test_lfwh_e2e_acceptance.py` | exit 0; results build/test-results/lean-factory-workflow-hardening.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bin/d3nexus`, `L13-L43`)**: Insert `"charter": "scripts/project_charter.py"` (after `"back-pressure"`), `"doctor": "scripts/doctor.py"` (after `"dev-config"`), and `"tune": "scripts/tune_lifecycle.py"` (after `"token-report"`), keeping `list(SUBCOMMANDS.keys()) == sorted(SUBCOMMANDS.keys())`.
- **New contract — Documentation sync (`SE-03`)**:
  - `skills/dev-designer/SKILL.md` (`L49`): replace `("security", "architecture", "concurrency", "contract", "acceptance", "quality_gate")` with the canonical 4 labels `("security", "architecture", "concurrency", "contract")`, note `"full" | "standard" | "skip"` validation in `check_task_contract.py`, and clarify that `> 2` non-test modules excludes ordinary docs outside `behaviour_doc_paths`.
  - `skills/dev-lifecycle/references/orchestration-roles.md` (`L71`, `L84`): note `review_tier` (`"full"` / `"standard"` / `"skip"`) and `scripts/_task_review_policy.py` (`is_production_path` module counting).
  - `skills/dev-lifecycle/references/project-charter.md`: add concise subsections for `d3nexus charter show|validate|init`, `d3nexus doctor`, and `d3nexus tune` (updating its ToC if `##` headings are added, or adding `###` subsections under an existing `##` heading so ToC anchors stay 100% valid).
  - `skills/dev-config/SKILL.md`: note `resets` (`5h`, `7d`) fields in `quota-check` and `quota-check --json`.
  - `skills/check-tasks/SKILL.md`: note `Charter: tier=<tier> | Back-Pressure: <status> (<awaiting>/<limit>)` in single-repo CLI cards.
  - `README.md` & `CHANGELOG.md`: add `d3nexus charter`, `d3nexus doctor`, `d3nexus tune`, and `scripts/release.sh --local-only` to command reference and `## [Unreleased]`.
- **New contract — `scripts/verify.sh` Section `"51"` (`L710`)**:
  - Append under `# 51. Lean Factory Workflow Hardening suites`:
    - `("51", "pytest", "tests/test_lfwh_task_review_policy_integration.py", 20, False),`
    - `("51", "pytest", "tests/test_lfwh_runner_worktree_and_release_integration.py", 25, False),`
    - `("51", "pytest", "tests/test_lfwh_charter_init_and_quota_integration.py", 25, False),`
    - `("51", "pytest", "tests/test_lfwh_doctor_integration.py", 20, False),`
    - `("51", "pytest", "tests/test_lfwh_tune_integration.py", 20, False),`
    - `("51", "pytest", "tests/test_lfwh_e2e_acceptance.py", 20, True),`

## Definition of Done

- [x] `bin/d3nexus` dispatches `charter`, `doctor`, and `tune` with strictly sorted `SUBCOMMANDS` keys (V2) — exit 0, 6 passed
- [x] All updated skill, reference, README, and CHANGELOG files pass `check_document.py` and stay strictly within UTF-8 byte and word caps (V2, V4) — exit 0, 6 passed, check_document.py 0 findings
- [x] All new Python CLI modules use standard library + kit siblings only, exit `2` cleanly on invalid CLI flags without tracebacks, and pass `verify.sh --static-only` (V2, V4) — exit 0, 6 passed, verify.sh --static-only PASS
- [x] Section `"51"` of `scripts/verify.sh` registers all six `tests/test_lfwh_*.py` suites and downstream doc/CLI regression suites pass (V2, V3) — exit 0, 6 + 83 passed
- [x] Lint, format, type, traceability, and static verification gates pass across all Allowed files (V4) — exit 0, ruff/mypy/check_document/BDD 24/24/verify.sh --static-only PASS
- [x] All 24 epic BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lean-factory-workflow-hardening.xml` (V5) — exit 0, 42 passed, XML written

## Dependencies & Blockers

- Blocked by [Task 01](task_01_unified_task_review_policy_and_contract_validation.md), [Task 02](task_02_runner_worktree_isolation_and_local_release_sync.md), [Task 03](task_03_quota_resets_charter_init_and_check_tasks_badge.md), [Task 04](task_04_pre_flight_doctor_command.md), and [Task 05](task_05_post_merge_tune_advisor.md).

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Revert `bin/d3nexus`, updated documentation files, `CHANGELOG.md`, and `scripts/verify.sh`; delete `tests/test_lfwh_e2e_acceptance.py`.

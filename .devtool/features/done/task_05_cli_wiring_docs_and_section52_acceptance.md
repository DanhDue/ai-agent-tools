---
id: "task_05_cli_wiring_docs_and_section52_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "kit_foundation_hygiene_and_memory"
dueDate: null
created: "2026-12-17T04:36:00+07:00"
modified: "2026-12-17T00:25:00Z"
completedAt: "2026-12-17T00:25:00Z"
labels: ["architecture", "contract", "cli"]
order: "a05"
review_tier: "full"
---

# Task 05: Wire d3nexus obs-next-id Subcommand, Synchronize Charter Documentation, and Register Section 52 Suites

Epic: [kit_foundation_hygiene_and_memory](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)

## Requirement Analysis

With native Android/iOS charter globs (`task_01`), source-aware observation log precedence and `allocate_next_id` (`task_02`), context-memory/worktree hardening (`task_03`), and global test Git-env/title isolation (`task_04`) in place, this final load-bearing integration task wires `"obs-next-id"` in alphabetical order inside `bin/d3nexus`, updates `skills/dev-lifecycle/references/project-charter.md` to document standalone Android Native and iOS Native glob detection, registers all five `tests/test_kfhm_*_integration.py` suites under Section `"52"` of `scripts/verify.sh` (`load_bearing_paths`), and validates end-to-end CLI flows including `d3nexus obs-next-id`, `d3nexus resume-context --close-obs`, `hooks/session-start`, and `d3nexus doctor` pre-flight separation.

## Files

Allowed files:
- `bin/d3nexus`
- `skills/dev-designer/SKILL.md`
- `skills/dev-lifecycle/references/project-charter.md`
- `skills/task-observer/references/how-to-log.md`
- `skills/task-observer/references/observation-log.md`
- `scripts/verify.sh`
- `tests/test_kfhm_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md`
- `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`
- `scripts/project_charter.py`
- `scripts/observation_log_tools.py`
- `scripts/resume_context.py`
- `hooks/session-start`
- `scripts/doctor.py`
- `tests/test_dtrp_design_risk_consumers_integration.py`
- `tests/test_task_observer_id_allocator.py`
- `tests/test_vint_prove_reuse_and_faults_integration.py`
- `tests/test_tto_docs_and_slimming.py`
- `tests/test_lfwh_doctor_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Inserting `"obs-next-id"` between `"obs-close"` and `"obs-search"` in `bin/d3nexus` satisfies `tests/test_vint_prove_reuse_and_faults_integration.py:831` (`list(SUBCOMMANDS.keys()) == sorted(SUBCOMMANDS.keys())`).
- Updating only `skills/dev-lifecycle/references/project-charter.md` (an unrestricted reference file) keeps `rules/CRITICAL_RULES.md`, `skills/dev-designer/SKILL.md`, `skills/dev-lifecycle/SKILL.md`, and `skills/dev-implementation/SKILL.md` completely untouched within their tight byte/word caps.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `bin/d3nexus` (`87` lines): `SUBCOMMANDS` (`L13-L45`) and `SUBCOMMAND_PREFIX_ARGS` (`L47-L51`).
  - `skills/dev-designer/SKILL.md` (`105` lines): `L23` (`## Least-Confident Decisions (exactly three entries)` pinned phrase restoration).
  - `skills/dev-lifecycle/references/project-charter.md` (`176` lines): `### Charter CLI (d3nexus charter)` (`L162-L169`).
  - `skills/task-observer/references/how-to-log.md` (`190` lines): `**Id and filename.**` (`L58-L82`).
  - `skills/task-observer/references/observation-log.md` (`349` lines): `## Layout` (`L10-L26`) and `## Assigning an id` (`L177-L204`).
  - `scripts/verify.sh` (`814` lines): `SUITES` list (`L711-L719`), adding `# 52. Kit Foundation Hygiene and Memory suites`.
- **Downstream Callers**: `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_task_observer_id_allocator.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_pcb_docs_contract_integration.py`, `tests/test_lfwh_doctor_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of Section `"52"` suites registered and passing; `0` findings in `check_document.py` and `verify.sh --static-only`.

### BDD SCENARIOS

Covers: KFHM-HP-07, KFHM-ST-04, KFHM-AR-04, KFHM-FR-04

```gherkin
Scenario: [KFHM-HP-07] [Tier C - Integration] bin/d3nexus dispatches obs-next-id in alphabetical registry order, project-charter docs list native mobile detection, and scripts/verify.sh registers Section 52 suites
Given the kit repository containing "bin/d3nexus", "skills/dev-lifecycle/references/project-charter.md", and "scripts/verify.sh"
When "./bin/d3nexus obs-next-id --log-dir <temp_obs_log>" runs against a temporary observation-log directory containing "0007-sample.md"
Then "bin/d3nexus" exits with code 0 and prints "0008", "list(SUBCOMMANDS.keys())" in "bin/d3nexus" equals "sorted(SUBCOMMANDS.keys())" with "obs-next-id" registered, "project-charter.md" documents standalone Android Native and iOS Native glob detection, and Section "52" of "scripts/verify.sh" lists all five "tests/test_kfhm_*_integration.py" suites

Scenario: [KFHM-ST-04] [Tier C - Integration] End-to-end d3nexus obs-next-id creation and resume-context --close-obs archival advance .id-floor monotonically
Given a temporary "skill-observations/" workspace pointed to by "D3NEXUS_OBS_DIR" whose "observation-log/archive/.id-floor" is "50"
When "./bin/d3nexus obs-next-id" mints ID "0051", a valid file "0051-end-to-end-item.md" is written into "observation-log/", and "./bin/d3nexus resume-context --close-obs 51 --obs-resolution 'Resolved in Stage 4'" runs
Then both CLI commands exit with code 0, "0051-end-to-end-item.md" moves to "observation-log/archive/0051-end-to-end-item.md" with "status: actioned", and "archive/.id-floor" remains >= 51

Scenario: [KFHM-AR-04] [Tier C - Integration] hooks/session-start degrades non-fatally and d3nexus doctor preserves its 5-check contract when D3NEXUS_OBS_DIR is missing
Given a healthy temporary repository on branch "main" and "D3NEXUS_OBS_DIR" set to "<tmp>/missing_shared_obs"
When "bash hooks/session-start" (with "CLAUDE_PLUGIN_ROOT" set) and "./bin/d3nexus doctor --repo <repo> --base main --json" execute
Then "hooks/session-start" exits with code 0 and emits valid JSON omitting the "task-observer log (pinned):" block
And "d3nexus doctor" exits with code 0 and reports "passed" equal to 5, "failed" equal to 0, and "verdict" starting with "DOCTOR: status=ok passed=5"

Scenario: [KFHM-FR-04] [Tier C - Integration] d3nexus resume-context --complete --close-obs aborts with exit 2 before rotating epic state when D3NEXUS_OBS_DIR is invalid
Given a temporary git repository with active state file ".devtool/state/abort_epic.md" and "D3NEXUS_OBS_DIR" pointing to "<tmp>/nonexistent_obs_root"
When "./bin/d3nexus resume-context --complete abort_epic 'Done' --close-obs 42 --no-sync-title" runs against that repository
Then the command exits with code 2, stderr contains "invalid D3NEXUS_OBS_DIR (root directory not found)", and ".devtool/state/abort_epic.md" remains unarchived in ".devtool/state/"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_e2e_acceptance_integration.py::test_kfhm_hp_07_d3nexus_obs_next_id_cli_docs_and_section52` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risk_consumers_integration.py tests/test_task_observer_id_allocator.py tests/test_vint_prove_reuse_and_faults_integration.py tests/test_tto_docs_and_slimming.py tests/test_pcb_docs_contract_integration.py tests/test_lfwh_doctor_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py bin/d3nexus tests/test_kfhm_e2e_acceptance_integration.py && ruff format --check bin/d3nexus tests/test_kfhm_e2e_acceptance_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && mypy --strict bin/d3nexus tests/test_kfhm_e2e_acceptance_integration.py && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-designer/SKILL.md skills/dev-lifecycle/references/project-charter.md skills/task-observer/references/how-to-log.md skills/task-observer/references/observation-log.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md --tasks .devtool/epic/kit_foundation_hygiene_and_memory/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kit-foundation-hygiene-and-memory.xml tests/test_kfhm_charter_mobile_globs_integration.py tests/test_kfhm_observation_log_tooling_integration.py tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_git_env_isolation_integration.py tests/test_kfhm_e2e_acceptance_integration.py` | exit 0; results build/test-results/kit-foundation-hygiene-and-memory.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bin/d3nexus`, `L32-L34`, `L47-L51`)**:
  - Insert `"obs-next-id": "scripts/observation_log_tools.py",` immediately after `"obs-close": "scripts/observation_log_tools.py",` and before `"obs-search": "scripts/observation_log_tools.py",` in `SUBCOMMANDS`.
  - Insert `"obs-next-id": ["next-id"],` immediately after `"obs-close": ["close"],` in `SUBCOMMAND_PREFIX_ARGS`.
- **Source (`skills/dev-designer/SKILL.md`, `L23`)**:
  - Replace `Include \`## Least-Confident Decisions\` (3 entries)` with `Include \`## Least-Confident Decisions\` (exactly three entries)` (`+13` bytes, `21,189 / 22,528` bytes) to restore the pinned contract wording verified by `tests/test_dtrp_design_risk_consumers_integration.py`.
- **Source (`skills/dev-lifecycle/references/project-charter.md`, `L162-L169`)**:
  - Extend the `d3nexus charter init` bullet to mention standalone Android Native (Gradle Kotlin DSL, `buildSrc`, `konsist-test`, Binary Compatibility Validator `api/` dumps) and standalone iOS Native (Tuist, SwiftPM, `ArchTests`, `.entitlements`) candidate glob detection alongside `PROJECT_RULES.md` and `.agents/rules/**`. Keep existing `##` headings unchanged so ToC anchors remain 100% valid.
- **Source (`skills/task-observer/references/how-to-log.md`, `L58-L82`, and `skills/task-observer/references/observation-log.md`, `L10-L26`, `L177-L204`)**:
  - Tag the untagged `## Layout` fenced block at `skills/task-observer/references/observation-log.md:12` as ```` ```text ```` so `check_document.py` (`MD040`) passes cleanly.
  - Add a one-sentence lead-in above the bash block in both files stating that when the `d3nexus` kit CLI is installed, callers should run `d3nexus obs-next-id` (`scripts/observation_log_tools.py next-id`), which acquires an exclusive `fcntl.flock` on `.obs.lock`, using the POSIX shell snippet below as the standalone non-kit fallback, and harmonize `observation-log.md:198-201` so `d3nexus obs-next-id` is named as preferred inside the kit while keeping the portability rule for the standalone POSIX fallback. Keep the single `next_id=$(( hi + 1 ))` `bash` block in each document intact so `tests/test_task_observer_id_allocator.py:23-29` (`assert len(matches) == 1`) continues to pass verbatim.
- **Source (`scripts/verify.sh`, `L711-L719`)**:
  - Append under `# 52. Kit Foundation Hygiene and Memory suites` in `SUITES`:
    - `("52", "pytest", "tests/test_kfhm_charter_mobile_globs_integration.py", 20, False),`
    - `("52", "pytest", "tests/test_kfhm_observation_log_tooling_integration.py", 20, False),`
    - `("52", "pytest", "tests/test_kfhm_resume_context_memory_integration.py", 25, False),`
    - `("52", "pytest", "tests/test_kfhm_git_env_isolation_integration.py", 20, False),`
    - `("52", "pytest", "tests/test_kfhm_e2e_acceptance_integration.py", 20, True),`

## Definition of Done

- [x] `bin/d3nexus` dispatches `obs-next-id` with strictly sorted `SUBCOMMANDS` keys and end-to-end `obs-next-id` -> `resume-context --close-obs` lifecycle passes (V2) — exit 0, 4 passed
- [x] `skills/dev-designer/SKILL.md`, `skills/dev-lifecycle/references/project-charter.md`, and `skills/task-observer/references/{how-to-log,observation-log}.md` restore `(exactly three entries)`, document standalone Android/iOS charter detection and `d3nexus obs-next-id`, preserve the pinned bash fallback block, and pass `check_document.py` (V2, V3, V4) — exit 0, 4 passed (V2), 83 passed (V3), 0 findings across 4 docs (V4)
- [x] `hooks/session-start` and `d3nexus doctor` preserve non-blocking / 5-check behavior under missing `D3NEXUS_OBS_DIR`, while `resume-context --complete --close-obs` aborts exit `2` before rotating state (V2) — exit 0, 4 passed
- [x] Section `"52"` of `scripts/verify.sh` registers all five `tests/test_kfhm_*_integration.py` suites and downstream CLI/doc/doctor regression suites pass (V2, V3) — exit 0, 4 passed (V2), 83 passed (V3)
- [x] `ruff check`, `ruff format --check`, `mypy --strict`, `check_document.py`, `check_bdd_traceability.py plan`, and `verify.sh --static-only` pass across all Allowed files (V4) — exit 0, 25/25 BDD covered, PASS
- [x] All 25 epic BDD scenarios pass with a fresh JUnit XML report at `build/test-results/kit-foundation-hygiene-and-memory.xml` (V5) — exit 0, 33 passed, 25/25 BDD covered

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/kit_foundation_hygiene_and_memory/task_01_charter_native_mobile_globs.md), [Task 02](../../epic/kit_foundation_hygiene_and_memory/task_02_observation_log_precedence_and_id_allocator.md), [Task 03](../../epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md), and [Task 04](../../epic/kit_foundation_hygiene_and_memory/task_04_test_git_env_and_checkout_title_isolation.md).

## References & Rollback

- Reference HLD: [kit_foundation_hygiene_and_memory.md](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)
- Rollback: Revert `bin/d3nexus`, `skills/dev-designer/SKILL.md`, `skills/dev-lifecycle/references/project-charter.md`, `skills/task-observer/references/how-to-log.md`, `skills/task-observer/references/observation-log.md`, and `scripts/verify.sh`; delete `tests/test_kfhm_e2e_acceptance_integration.py`.

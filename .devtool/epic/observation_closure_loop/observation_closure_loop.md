# Observation Closure Loop High-Level Design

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
- [Observations Addressed](#observations-addressed)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `observation_closure_loop`
- **Status**: Draft (Stage 2, awaiting Gate 2)
- **PIC**: `danhdue`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Observation Closure Loop Design](2026-12-23-observation-closure-loop-design.md)
- **Change kind**: feature
- **Design model**: `claude-fable-5-2`

## Background

An observation in the task-observer log is closed by a separate manual step, and that step is skipped. The source spec checked three observations against `main`:

1. **A landed epic leaves its observations open (`#2505`)**. `scripts/resume_context.py --complete` accepts `--close-obs <ids>` (`L4735-L4746`, `L5119-L5145`), but the list is typed by hand and the finishing skill names the flag only in a shell comment (`skills/finishing-a-development-branch/SKILL.md:138`). Three epics that landed between 2026-12-19 and 2026-12-23 left 57 cited observations open. The HLDs cite ids in prose, in three notations, so no tool can read them.
2. **The close command and its documentation disagree (`#2509`)**. `d3nexus obs-close` rewrites the file and moves it to `archive/` in one call (`scripts/observation_log_tools.py:734-824`). The task-observer references describe a one-day grace period. The strict check already rejects a resolved file in the active directory (`ACTIVE_ROOT_STATUSES`, `scripts/observation_log_tools.py:25`, `L877`), so the references are the side that is wrong. `obs-close` can only write `actioned` (`L605`), and it drops the `parked_until` text of a parked entry without a message.
3. **A staged fix is recorded as delivered (`#2506`)**. Step 6 of the weekly review writes `status: actioned` before the delivery step (`skills/task-observer/references/weekly-review.md:408-421`). The batch of 2026-11-18 was archived as `actioned` and never installed. The references place staged updates in `[workspace folder]/skill-updates/`, while the kit has them in `skill-observations/skill-updates/`; no tool reads either.

## Goals and Non-Goals

### Goals

1. **One close path**: `d3nexus obs-close --status actioned|declined|superseded`, with the parked condition kept in the resolution.
2. **A table that tools read**: the section `## Observations Addressed` in a spec and in an HLD, one parser, and the command `d3nexus obs-close-epic` that closes the `resolved` ids and notes the `partial` ids after the epic is on its base branch.
3. **A net for a missed close**: `d3nexus obs-check` warns for each open id of a `Done` epic, and reports the age and staleness of each staged batch.
4. **Design-time and Gate 5 visibility**: `check_epic_readiness.py` validates the table, and `audit_epic.py` prints one line that the Gate 5 report shows.
5. **References that match the tools**: no grace period, a resolved status only through `obs-close`, a staged fix recorded as `parked` under a fixed `parked_until` prefix, and one staging path.
6. **Wiring**: the finishing skill, the finish prompt of `resume_context.py`, `dev-brainstorming` and `dev-designer` name the table and the command; Section `"61"` of `scripts/verify.sh` registers the six new suites.

### Non-Goals

- No change to how an observation is created, numbered or searched.
- No removal of `resume_context.py --close-obs`.
- No close step for work without an HLD (a fix branch or a standalone plan).
- No implementation of the items of the 2026-11-18 batch that are not live.
- No fix for the quality gate walking into git-ignored folders (`#2512`).
- No new status value, and no new lines in `observation_log_tools.py check --warn-only`, which `scripts/verify.sh` runs.
- No backfill of the table into epics that are already `Done`.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01)"]
        CLOSE["observation_log_tools.py: obs-close --status, parked condition kept"]
    end

    subgraph W2["Wave 2 (task_02)"]
        PARSE["observation_log_tools.py: parse_observations_addressed"]
        EPICCLOSE["observation_log_tools.py + bin/d3nexus: obs-close-epic --base"]
    end

    subgraph W3["Wave 3 (task_03, task_04)"]
        CHECK["observation_log_tools.py: obs-check landed-epic and staged-batch warnings"]
        READY["check_epic_readiness.py: R7 findings for the table"]
        AUDIT["audit_epic.py + lifecycle_runner.py: OBSERVATIONS_ADDRESSED line"]
    end

    subgraph W4["Wave 4 (task_05)"]
        REFS["skills/task-observer/references: one close path, staged as parked, one staging path"]
    end

    subgraph W5["Wave 5 (task_06)"]
        WIRE["finishing skill, resume_context.py finish prompt, dev-brainstorming, dev-designer"]
        V61["scripts/verify.sh Section 61 + end-to-end acceptance"]
    end

    CLOSE --> PARSE
    PARSE --> EPICCLOSE
    EPICCLOSE --> CHECK
    PARSE --> READY
    PARSE --> AUDIT
    CLOSE --> REFS
    CHECK --> REFS
    EPICCLOSE --> WIRE
    READY --> V61
    AUDIT --> V61
    REFS --> V61
    WIRE --> V61
```

The life of one observation that an epic addresses:

```mermaid
sequenceDiagram
    participant D as dev-designer
    participant R as check_epic_readiness.py
    participant A as audit_epic.py
    participant F as finishing skill
    participant C as obs-close-epic
    participant L as observation log
    D->>R: HLD with the Observations Addressed table
    R-->>D: R7 findings (malformed row, unknown id, missing section)
    A-->>F: OBSERVATIONS_ADDRESSED line at Gate 5
    F->>C: obs-close-epic <epic_dir> --base <base> after land
    C->>C: git show <base>:<HLD>, Status starts with Done
    C->>L: close each resolved id, append a note to each partial id
    Note over L: obs-check warns when a Done epic still has an open resolved id
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Close one observation | `scripts/observation_log_tools.py` | `update_frontmatter_for_close`, `close_observations`, CLI `close` (`--status`, `--resolution`, `--date`) |
| The table | `scripts/observation_log_tools.py` | `parse_observations_addressed(text)`; the only parser of `## Observations Addressed` |
| Close for an epic | `scripts/observation_log_tools.py`, `bin/d3nexus` | CLI `close-epic` (`d3nexus obs-close-epic <epic_dir> [--base <branch>] [--dry-run]`) |
| Log check reports | `scripts/observation_log_tools.py` | `check_observation_log`; the landed-epic and staged-batch warnings are printed by `obs-check` only |
| Design-time validation | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `check_metadata` (`R7`) calls the new `_check_observations_addressed` |
| Gate 5 line | `skills/dev-implementation/resources/scripts/audit_epic.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `OBSERVATIONS_ADDRESSED:` before `Result:`; key `observations_addressed` in `build/quality/epic_audit.json`; `render_final_executive_report` |
| Finish sequence | `skills/finishing-a-development-branch/SKILL.md`, `scripts/resume_context.py` | Pre-Finish Hook, `--emit-prompt finish`, brief role `stage4-integrator` |
| Review procedure | `skills/task-observer/references/` | `observation-log.md`, `how-to-log.md`, `weekly-review.md`, `surfacing-and-acting.md`, `session-start.md`, `skill-authoring.md` |
| CI registry | `scripts/verify.sh` | Section `"61"` entries in `SUITES` |

Troubleshooting: when `obs-close-epic` refuses an epic that has landed, read the HLD on the base branch with `git show <base>:.devtool/epic/<epic_dir>/<epic_dir>.md` and check its `Status` line and its table; the command never reads the files of the checkout.

## Module Contracts and Interfaces

1. **`parse_observations_addressed(text: str) -> ObservationsAddressed`** (`scripts/observation_log_tools.py`):
   - Returns a value with `declared: bool` (the section exists), `resolved: tuple[int, ...]`, `partial: tuple[tuple[int, str], ...]` (id and the `Still open` text) and `errors: tuple[str, ...]`.
   - The section body is the single line `None.`, or one table with the header `Observation | Outcome | Still open`. `Outcome` is `resolved` or `partial`. An error is recorded for: a body that is neither form, an id that is not a number, a repeated id, an unknown outcome, `partial` with an empty third cell, and `resolved` with a non-empty third cell. A leading `#` on an id is accepted.
   - Three helpers in the same module serve the other tasks: `hld_status(text) -> str` (the Meta Data `Status` value without emphasis marks), `observation_state(log_dir, obs_id) -> str` (`active`, `archived` or `missing`) and `pinned_log_dir() -> Path | None` (the log as `obs-check` resolves it, or `None`). `check_epic_readiness.py` and `audit_epic.py` load the module by path through `design_risks.observation_log_module()`.
2. **`d3nexus obs-close [--status actioned|declined|superseded]`**: default `actioned`. When the entry was `parked`, stdout carries `note: #<id:04d> was parked until: <condition>` and the stored resolution is `<resolution> (was parked until: <condition>)`.
3. **`d3nexus obs-close-epic <epic_dir> [--base <branch>] [--dry-run] [--log-dir <dir>]`**:
   - Reads `.devtool/epic/<epic_dir>/<epic_dir>.md` (then the legacy `.en.md` name) with `git show <base>:<path>`; `--base` defaults to the current branch.
   - Exit `2`, nothing changed: base is `epic/*`; the HLD is not on the base; its `Status` does not start with `done` (case-insensitive); the section is missing; the parser reports an error; an id is in neither `observation-log/` nor `archive/`; the log cannot be resolved.
   - Exit `0`, one line, nothing changed, log not needed: the section is `None.`.
   - Otherwise: each `resolved` id is closed with the resolution `Resolved by epic <epic_dir>, on <base> at <short sha>`; each `partial` id gets the body paragraph `**Status note (<date>, epic <epic_dir>, <short sha>):** Partly delivered. Still open: <text>` with its frontmatter untouched; an archived id is skipped with one line; a note naming the same epic is not added twice. Every row is validated before the first write (a missing id, an id shared by two active files, an active file without frontmatter), and the `resolved` ids are closed by one batch call.
4. **`d3nexus obs-check`** adds, before the summary line and without changing the exit code:
   - `  WARN landed epic <epic_dir> lists #<id:04d> as resolved but it is open: run d3nexus obs-close-epic <epic_dir>` for each HLD under `.devtool/epic/` of the checkout it runs from whose `Status` starts with `done`, and `  WARN landed epic <epic_dir>: malformed Observations Addressed table` when the parser reports an error for such an HLD;
   - `  WARN staged batch <date> is <n> days old` for each folder `skill-updates/<YYYY-MM-DD>/` beside the log directory, and `  WARN staged batch <date>: live skills/<name> changed after staging` for each staged skill `<name>` whose `skills/<name>` has a commit with a committer date on a later calendar day.
5. **`check_epic_readiness.py`** (`R7`): `WARN` for a missing section on an HLD that the design-risk check treats as current; no finding on a legacy HLD (`[SE-02]`); `FAIL` for each parser error and for an id in neither directory; `WARN` for an archived id unless the HLD `Status` is `Done`; one `NOTE` and no id check when the log cannot be resolved.
6. **`audit_epic.py`** prints, directly before `Result:`, one of `OBSERVATIONS_ADDRESSED: resolved=<ids> partial=<ids>` (ids joined by commas, `none` for an empty list), `OBSERVATIONS_ADDRESSED: none declared`, `OBSERVATIONS_ADDRESSED: section missing` or `OBSERVATIONS_ADDRESSED: malformed`. It writes the key `observations_addressed` of `epic_audit.json` as `{"state": "declared"|"none"|"missing"|"malformed", "resolved": [<ids>], "partial": [<ids>]}`. It never reads the observation log.
7. **`lifecycle_runner.py`** (`render_final_executive_report`) adds the same line, rebuilt from a current `epic_audit.json`, after the review block and directly before `## Review Lifecycle Summary`, so the lines that four suites assert by position stay where they are; without a current receipt it prints `OBSERVATIONS_ADDRESSED: unknown (no current audit receipt)`.
8. **The references word the rule without the phrase `grace period`**: the phrase test of `task_05` forbids it in every file under `skills/task-observer/`, so the Archival sections say `A resolved entry never stays in observation-log/.` in its place (`[SE-05]`). Both sections keep the sweep on every write as a repair step for a file that a hand edit left behind, without the date comparison.

## Least-Confident Decisions

### LCD-1: The landed state is read from the base branch

- **Assumption**: The Pre-Finish Hook commits `Status: Done` on the epic branch before `integrate_branch.py land`, so `Done` in the HLD at `<base>` exists only after the epic has landed, and the HLD path on the base is `.devtool/epic/<epic_dir>/<epic_dir>.md` or its legacy `.en.md` name.
- **If wrong**: `obs-close-epic` refuses an epic that has landed, or closes observations of an epic whose HLD was marked `Done` on the base by another route; shows first in the end-to-end acceptance of `task_06`.
- **Tasks**: `task_02_observations_addressed_table_and_obs_close_epic.md`, `task_06_lifecycle_wiring_section61_and_e2e_acceptance.md`

### LCD-2: The readiness warning reaches only two fixture builders

- **Assumption**: Five assertions in four test files pin a readiness count of warnings, and their HLDs come from two builders (`feature_hld` of `tests/dtrp_support.py` and `build_ready_epic` of `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`), so giving those builders the section keeps every pinned count. Nineteen test files write a current HLD; none of the others asserts the absence of a warning.
- **If wrong**: another suite that runs readiness on a current HLD fails on one extra `R7 WARN`; shows first in the `REGRESSION` row of `task_04` or at Gate 4.
- **Tasks**: `task_04_readiness_audit_and_gate5_line.md`

### LCD-3: Staleness is a committer date compared with a folder name

- **Assumption**: A staged batch folder is named `YYYY-MM-DD`, each of its sub-folders is a skill name that maps to `skills/<name>` in the repository that holds `skill-observations/`, and "changed after staging" can be decided from committer dates by calendar day.
- **If wrong**: `obs-check` prints a stale line for a skill that did not change, or misses one whose commits carry an old committer date after a rebase; shows first in `task_03` tests or at the first weekly review.
- **Tasks**: `task_03_obs_check_landed_epics_and_staged_batches.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`e88c7cd1`); no other epic is in flight in this repository.
- **Downstream Callers**: `tests/test_observation_log_hygiene.py`, `tests/test_kfhm_observation_log_tooling_integration.py`, `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_asdl_e2e_acceptance_integration.py` (callers of `observation_log_tools.py` and of `resume_context.py --close-obs`); `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_rpcph_e2e_acceptance_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py` (readiness counts); `tests/test_vint_audit_and_flag_integration.py` (last two audit lines); `tests/test_lfwh_e2e_acceptance.py` (order of the `bin/d3nexus` command table).
- **Pinned outputs found before BDD authoring**:
  - `tests/test_observation_log_hygiene.py:351-405` asserts that the parked condition text is absent from the archived file; it changes in `task_01`. The same file has three `mypy` errors on `main` (`L820`, `L824`, `L829`), which `task_01` removes with one annotation.
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` does not pass `ruff format --check` on `main`; `task_04` lints and type-checks it and leaves its formatting alone.
  - `tests/test_observation_log_hygiene.py:541-543` asserts `--close-obs` in the finishing skill; it changes in `task_06`.
  - `tests/test_kfhm_observation_log_tooling_integration.py:255`, `:260` assert the `obs-check` summary line with `in`; the line keeps its text.
  - `tests/test_kfhm_e2e_acceptance_integration.py:232-233` asserts the alphabetical order of `SUBCOMMANDS`; `obs-close-epic` is inserted between `obs-close` and `obs-new`.
  - `tests/test_vint_audit_and_flag_integration.py:176-181` reads the last two lines of the audit output; the new line is printed before `Result:`.
  - `tests/test_asdl_e2e_acceptance_integration.py` pins the entries of Section `"56"`; the new suites go to a new Section `"61"`.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/observation_closure_loop/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-epic.xml tests/test_ocl_close_status_and_parked_integration.py tests/test_ocl_addressed_table_and_close_epic_integration.py tests/test_ocl_check_reports_integration.py tests/test_ocl_readiness_and_audit_integration.py tests/test_ocl_references_integration.py tests/test_ocl_e2e_acceptance_integration.py -> build/test-results/ocl-epic.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| `obs-close --status`, parked condition, batch pre-validation | Task 01 | `tests/test_ocl_close_status_and_parked_integration.py` |
| Table parser, `obs-close-epic` on a base branch, refusals, `None.` | Task 02 | `tests/test_ocl_addressed_table_and_close_epic_integration.py` |
| `obs-check` landed-epic and staged-batch warnings | Task 03 | `tests/test_ocl_check_reports_integration.py` |
| Readiness `R7` findings, audit line, Gate 5 report | Task 04 | `tests/test_ocl_readiness_and_audit_integration.py` |
| Task-observer references | Task 05 | `tests/test_ocl_references_integration.py` |
| Finish wiring, Section `"61"`, design to close end to end | Task 06 | `tests/test_ocl_e2e_acceptance_integration.py` |

## Verification Environment

- **Data Isolation**: Every Tier C test builds its git repository and its observation log under `tmp_path`. Every test that runs a command which resolves the log (`obs-close`, `obs-close-epic`, `obs-check`, `check_epic_readiness.py`) sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`, or passes `--log-dir`, and removes `D3NEXUS_OBS_LOG` from the environment of the command, because the resolver reads that variable first (`scripts/observation_log_tools.py:120-122`).
- **Forbidden live stores**: the observation log of the host (`skill-observations/observation-log/` of the kit checkout) and `skill-observations/skill-updates/`. The fallback in `_default_pinned_log_dir` (`scripts/observation_log_tools.py:92-108`) resolves to the kit installation, so a test that leaves `D3NEXUS_OBS_DIR` unset would read the live log.
- **Live-Store Sentinel**: `OCL-HP-01` asserts that every path the command prints is under `tmp_path`.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites.

## Comprehensive BDD Scenario Coverage

The adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `OCL-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`), one scenario per dimension for each of Tasks 01 to 06.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2505 | resolved | |
| 2506 | resolved | |
| 2509 | resolved | |

## Rollout Strategy and Mitigation

1. **Waves**: Task 01, then Task 02, then Tasks 03 and 04 in parallel, then Task 05, then Task 06. Tasks 01, 02 and 03 edit `scripts/observation_log_tools.py` and run one after the other.
2. **Batch of 2026-11-18 (`[SE-01]`)**: the reconciliation report is [batch_2026_11_18_reconciliation.md](batch_2026_11_18_reconciliation.md). After Gate 5, Role 2.1 creates one observation with `d3nexus obs-new` for each of the six groups in the report's section "Follow-up Observations" (nine `not live` lines and three partial gaps, grouped by need), then deletes `skill-observations/skill-updates/2026-11-18/` and its entry in `PENDING.md`. The step is owned by the `(Gate 5)` item of Task 06. Preconditions: Gate 5 signed, the report read by Role 1.0. Command: `d3nexus obs-new --slug <slug>` per group, then `rm -r skill-observations/skill-updates/2026-11-18`. Pass signal: `d3nexus obs-check` prints no `staged batch 2026-11-18` line. Rollback: none for the deletion (the folder is git-ignored); the report keeps the list of its contents.
3. **First use**: this epic's own table is closed with `d3nexus obs-close-epic observation_closure_loop --base main` after it lands.
4. **Release**: the new table and command reach other sessions with the next release; until then a session on the kit reads the skills from the working tree.
5. **Rollback**: each task lands as its own commit on the epic branch; reverting one restores the earlier behaviour with no data migration. Observations closed by `obs-close-epic` stay closed; they are found with `d3nexus obs-search --include-archive`.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_obs_close_status_and_parked_condition.md) | 1 | `obs-close --status`, parked condition kept (`#2509`) | `OCL-HP-01`, `OCL-EC-01`, `OCL-ST-01`, `OCL-AR-01`, `OCL-FR-01` | `standard` |
| [Task 02](task_02_observations_addressed_table_and_obs_close_epic.md) | 2 | Table parser, `obs-close-epic`, `bin/d3nexus` (`#2505`) | `OCL-HP-02`, `OCL-EC-02`, `OCL-ST-02`, `OCL-AR-02`, `OCL-FR-02` | `full` |
| [Task 03](task_03_obs_check_landed_epics_and_staged_batches.md) | 3 | `obs-check` warnings (`#2505`, `#2506`) | `OCL-HP-03`, `OCL-EC-03`, `OCL-ST-03`, `OCL-AR-03`, `OCL-FR-03` | `full` |
| [Task 04](task_04_readiness_audit_and_gate5_line.md) | 3 | Readiness `R7`, audit line, Gate 5 report (`#2505`) | `OCL-HP-04`, `OCL-EC-04`, `OCL-ST-04`, `OCL-AR-04`, `OCL-FR-04` | `full` |
| [Task 05](task_05_task_observer_references.md) | 4 | References for one close path and staged fixes (`#2509`, `#2506`) | `OCL-HP-05`, `OCL-EC-05`, `OCL-ST-05`, `OCL-AR-05`, `OCL-FR-05` | `full` |
| [Task 06](task_06_lifecycle_wiring_section61_and_e2e_acceptance.md) | 5 | Finish wiring, skill text, Section `"61"`, end-to-end acceptance | `OCL-HP-06`, `OCL-EC-06`, `OCL-ST-06`, `OCL-AR-06`, `OCL-FR-06` | `full` |

## Spec Errata

- **[SE-01] Unit 4 runs outside the worker pool**: Spec section "Unit 4: Reconcile the Batch of 2026-11-18". The reconciliation reads a git-ignored folder of the host and writes to the shared observation log, which a pooled worker must not do. Role 2.1 writes the report at Stage 2 and commits it in the epic folder, not under `docs/reports/`; the new observations and the deletion happen after Gate 5 (Rollout Strategy, step 2). The spec asks for one observation for each `not live` item; the report groups the nine items into six observations, because several items state one need for two skills.
- **[SE-02] A legacy HLD gets no readiness finding for a missing table**: Spec decision D5. The warning is given to an HLD that the design-risk check treats as current. A packaged HLD without a `Change kind` line is legacy for that check (`skills/dev-implementation/resources/scripts/design_risks.py:612-614`) and gets no finding, so the 31 test files that run readiness on older fixtures keep their output.
- **[SE-03] The audit line has four forms**: Spec section "Unit 1", Gate 5. Besides the two forms of the spec, `audit_epic.py` prints `section missing` and `malformed`, so the Gate 5 reader can tell an epic that declares nothing from one that has no table.
- **[SE-04] The Orchestrator runs the close, not the integrator**: Spec section "Unit 1", "After the merge". The spec has the finish prompt, which also briefs the `stage4-integrator` role, run the command. The command writes to the shared, git-ignored observation log, where a wrong close cannot be restored by git. The Orchestrator runs `d3nexus obs-close-epic` after the integrator returns `LANDED`; the integrator brief states that the integrator never runs it.
- **[SE-05] The references do not use the words of the spec for the missing wait**: Spec section "Unit 2", References. The spec has the references state "that there is no grace period". The phrase test of `OCL-EC-05` forbids the phrase `grace period` in every task-observer file, so that the old rule cannot come back unnoticed; the references state the same rule as `A resolved entry never stays in observation-log/.`

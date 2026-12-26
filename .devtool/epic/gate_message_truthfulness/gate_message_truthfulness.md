# Gate Message Truthfulness High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Findings Verified Before Design](#findings-verified-before-design)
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

- **Epic name**: `gate_message_truthfulness`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: `d3nexus`, the next version after `v1.49.0`
- **Platform**: Python 3.9+ stdlib CLI and Markdown (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Gate Message Truthfulness Design](2026-12-26-gate-message-truthfulness-design.md)
- **Change kind**: feature
- **Design model**: `claude-opus-5-6`

## Background

The gates of the kit stop work for good reasons, but the text they print often sends the reader somewhere else. The reader is mostly an agent, and it acts on the text: it fixes the wrong thing, waits for the wrong hour, or starts a fix round for a check that never ran.

Some checks also come too late or fail without a reason, weak evidence looks like strong evidence, and the check for parallel work reads old plans while it misses the branches of today. Twelve observations describe these cases. This epic repairs each of them where it arises.

## Goals and Non-Goals

### Goals

1. Readiness, the compact gate, the quota check and exit code 3 name the real cause (Units 1 to 4).
2. A review record has clear sections for every program that reads it, and the quota of the reviewers can be checked before a review (Unit 5).
3. The design check warns about ids that the done gate can never see, and stops failing in three cases that are no defects (Unit 6).
4. A RED run whose test file did not load is disclosed as weak evidence (Unit 7).
5. The check for parallel work asks git, and prints the order of the queue also when files conflict (Unit 8).

### Non-Goals

- No gate becomes stricter: no new failure, and no change to the done gate or to the negative proof.
- The fallback to a same-family reviewer stays the default. Only the texts change.
- No new script, service, background job or stored file.
- No common message format for all gates, and no change to how quota is fetched.
- A review of a merged epic is still added to the record by hand.
- `docs/dev-config-quick-guide.en.md` is not changed. It has a mirror in another language, and the help text and the skill already hold the new options.

## Findings Verified Before Design

Checked on 2026-12-26 at `78880c6f`. The files that this epic changes are the same there as at `cc28f9a7`, the base that the order of Role 1.0 names, except `CHANGELOG.md` and `scripts/verify.sh`. `D` stands for `skills/dev-implementation/resources/scripts`.

| # | Finding | Effect on the design |
|---|---|---|
| 1 | The case of observation 2525 was reproduced in a temporary repository: three contract problems, and R1 quotes the TIER-B warning about a folder. | `GMT-HP-01` uses exactly this case. |
| 2 | `compute_execution_order.py` prints its errors to stderr only, and the scenario coverage runs inside the process of readiness. | The rule for messages gets the output as text, not a process result (`[SE-01]`). |
| 3 | The text of a skipped capability is `skipped_after_failure: clippy`, not `skipped: clippy failed first`. | The text stays as it is (`[SE-02]`). |
| 4 | The reset time at the top level of the quota data describes the 5-hour window for Claude and Codex, and the month for Kiro. For Antigravity it is the time of the model pool that was read first. | It may only stand in for the window that it describes (`[SE-03]`). |
| 5 | Not two but eighteen functions find the rounds of a review record on their own. Fourteen of them do not end a round at every level-two heading, or recognise a code fence by a rule of their own: eight readers, and six writers that would put a decision or a header line into the section behind the round. | Unit 5 changes the fourteen in one task (`[SE-04]`). |
| 6 | In 218 review records of the four repositories, no level-two heading stands inside an active round, outside code fences. | No old record changes its meaning. |
| 7 | The output of `run_external_review.py triage` holds no heading `## Round <number>`. | The rule for the lifecycle runner can depend on such a heading, so its reading of the triage output does not change. |
| 8 | A pytest run with a node id in a file that does not load ends with exit code 4, which the red run already refuses. Without a node id it ends with 2 and prints `Interrupted: 1 error during collection`. | The signature for pytest is this whole line (`[SE-05]`). |
| 9 | The rule of D2 flags 79 of 1,416 finished tasks. It finds the three broken tasks of `nexus_community_tab`. | It is a warning, and it is silent for tasks that are done. |
| 10 | `skills/dev-designer/SKILL.md` has 22,494 of 22,528 bytes, `skills/dev-implementation/SKILL.md` 4,445 of 4,470 words, `skills/dev-lifecycle/SKILL.md` 2,495 of 2,500 words and `rules/CRITICAL_RULES.md` 8,192 of 8,192 bytes. | The last two are not changed. In the first two, a new sentence replaces an old one. |
| 11 | `feature/land-drops-rust-target` landed on local `main` as `78880c6f`. | The epic starts behind it, and `CHANGELOG.md` already has a section "Unreleased". |
| 12 | The kit's own scenario suites run each pytest RED row with one node id and import the module inside the test. | None of the tasks of this epic gets the new mark itself. |
| 13 | A prototype of the new rule in Unit 5 and Unit 7 ran on 2026-12-26 against all 43 test files that hold a review record or a result of the negative proof. 41 passed. Three tests in the two other files failed; with four changed lines they pass. | Task 05 and Task 07 amend these two files (`[SE-13]`, `[SE-14]`). |
| 14 | A Node test that reached its assertion can print `Error [ERR_MODULE_NOT_FOUND]` at the start of a line. So can a test of every other runner print the line of its load failure. For a file that did not load, each runner has a report in a fixed form. | The report decides, not the line (`[SE-14]`). |

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01, task_02)"]
        READY["check_epic_readiness.py: first problem, number, command"]
        GATE["verify_polyglot_registry.py: only logs of this run"]
    end

    subgraph W2["Wave 2 (task_03, task_06)"]
        QUOTA["run_external_review.py: reset of the window that blocks"]
        CONTRACT["check_task_contract.py, result_reports.py: warn early, no false failure"]
    end

    subgraph W3["Wave 3 (task_04, task_07)"]
        FAMILY["critic_review.py: one answer for excluded families"]
        RED["RED run that did not load: evidence, brief, audit, proof"]
    end

    subgraph W4["Wave 4 (task_05, task_08)"]
        RECORD["Every reader ends a round at the same heading; quota-check --review"]
        GITWORK["sync_task_status.py: branches, worktrees, recent plans, queue order"]
    end

    subgraph W5["Wave 5 (task_09)"]
        TEXTS["Skill texts"]
    end

    subgraph W6["Wave 6 (task_10)"]
        ACC["verify.sh section 70, CHANGELOG, end-to-end acceptance"]
    end

    GATE --> QUOTA
    READY --> CONTRACT
    QUOTA --> FAMILY
    CONTRACT --> RED
    FAMILY --> RECORD
    RED --> GITWORK
    RECORD --> TEXTS
    GITWORK --> TEXTS
    TEXTS --> ACC
```

Who asks for the excluded families after this change:

```mermaid
flowchart LR
    HLD["HLD: Design model"] --> ONE["critic_review.author_families"]
    ARCH["architect binding"] --> ONE
    PROG["programmer binding"] --> ONE
    ONE --> RUN["run_external_review.py: candidates, exit code 3, warning for --cli"]
    ONE --> AUD["critic_review.py: judgement of a record in the audit"]
    ONE --> CFG["dev_config.py review --epic"]
```

What happens with a RED row whose test file does not load:

```mermaid
sequenceDiagram
    participant A as Author
    participant T as run_task_checks
    participant R as _stack_lifecycle_registry
    participant E as evidence file
    participant V as reviewer brief
    participant G as Gate 4 audit
    A->>T: red
    T->>T: run the row, compare with Expect
    T->>R: load_failure(command, output)
    R-->>T: True
    T->>E: outcome PASS, red_kind load-failure
    T-->>A: RED_KIND line
    V->>E: read the rows with red_kind
    V-->>A: say for each scenario why its test fails without the change
    G->>E: count the rows with red_kind
    G-->>A: section "RED by load failure", weak evidence, same result
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Readiness messages | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `sub_check_failure`; stdout before stderr, a problem line before the last line |
| Compact gate output | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | `format_compact_output`; a log is shown only through a reference of this run |
| Reset hints | `skills/dev-implementation/resources/scripts/run_external_review.py` | `_format_quota_reset_hint`, `evaluate_provider_quota`; one hint for each window that blocks |
| Excluded families | `skills/dev-implementation/resources/scripts/critic_review.py` | `AuthorFamilies`, `author_families`; callers: the runner, `excluded_review_families`, `scripts/dev_config.py` |
| Rounds of a review record | `skills/dev-implementation/resources/scripts/run_external_review.py` | `rounds_in`, `archive_superseded_rounds`; the same rule in `critic_review.py`, `check_tasks.py`, `lifecycle_runner.py` |
| Quota before a review | `scripts/dev_config.py` | `cmd_quota_check_review`, which asks the preflight of the runner |
| Design checks | `skills/dev-implementation/resources/scripts/check_task_contract.py` | `warn_ids_outside_tier_c`, `_is_playwright_spec`, `check_surgical_anchors` |
| Names of test cases | `skills/dev-implementation/resources/scripts/result_reports.py` | `normalize_case_name` |
| Load failures | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` | `load_failure`, one signature for each runner; readers: `run_task_checks.py`, `audit_epic.py`, `prove_epic_tests.py`, `resume_context.py` |
| Parallel work | `skills/dev-implementation/resources/scripts/sync_task_status.py` | `analyze_epic_conflicts`, `git_overlaps`; only an active task gives exit code 1 |

## Module Contracts and Interfaces

Each contract is written in full in the task that builds it.

| Contract | Built by | Used by |
|---|---|---|
| `sub_check_failure(stdout, stderr, problems, command) -> str` | Task 01 | three sub-checks of R1 |
| `format_compact_output` without the lookup by file name | Task 02 | compact gate |
| `_format_quota_reset_hint(q_data, windows) -> str` | Task 03 | `evaluate_provider_quota`, and through it exit code 3 and `quota-check --review` |
| `author_families(root, hld_text, ...) -> AuthorFamilies` | Task 04 | runner, critic module, `dev_config.py` |
| `dev_config.py review --epic <epic_dir>`, additional JSON keys | Task 04 | Gate 2 prompt |
| A round ends at a level-two heading outside a code fence | Task 05 | eight readers and six writers |
| `dev_config.py quota-check --review`, exit code 0 or 2 | Task 05 | people and agents before a review |
| Warning about ids outside TIER-C reports | Task 06 | `R1 WARN` of readiness |
| `red_kind: "load-failure"` on a RED row | Task 07 | status, brief, audit |
| `check-conflicts [epic_dir] [--files PATH...]`, additional JSON keys | Task 08 | Stage 1, Stage 2, start of Stage 3 |

## Least-Confident Decisions

### LCD-1: Any Level-Two Heading Ends a Round

- **Assumption**: No program and no person puts a level-two heading into a round, outside a code fence, and expects the text behind it to count as a part of the round.
- **If wrong**: Findings behind such a heading are no longer open, so `check` can pass while a finding has no decision. That is the dangerous direction. The epic `external_review_isolation_and_failover` feared this case and decided the opposite: its scenario `ERIF-EC-05` keeps the findings below `## Summary` and `## Findings` in the round. It had no record with such a heading, and 218 records hold none today: the runner puts the text of the reviewer into a code fence and writes only headings of level three itself. The approved spec changes this decision (`[SE-13]`). `GMT-AR-04` holds that all readers agree, `GMT-FR-07` that no writer leaves the round. A person who adds findings to a round by hand has to use a heading of level three.
- **Tasks**: `task_05_review_record.md`

### LCD-2: The Report of the Runner Identifies a Load Failure

- **Assumption**: Each runner says in its own report, in a fixed form, that a file did not load or that nothing ran. A single line is not enough, because a test can print it (`[SE-14]`). All samples fit, and only the two of Gradle are written by hand.
- **If wrong**: A sound RED row gets the mark, and the reviewer answers one more question; or a load failure stays without a mark, as today. Neither changes a result. A test that prints the whole report of its runner gets the mark by mistake, and a runner that changes the form of its report loses it. The rule asks for the report of the runner that the command names, so a text of another runner inside the output of a test does not count. The sample for Gradle is written by hand.
- **Tasks**: `task_07_red_kind.md`

### LCD-3: Git Shows Who Works on the Same Files

- **Assumption**: Work of today is on an unmerged local branch, in a changed worktree or in a plan of the last 14 days, and `git cherry` recognises the branches whose commits are on the base in another form.
- **If wrong**: A branch that was rebased with conflicts stays in the notes until it is 14 days old or deleted, and work on another machine stays invisible. The output is a note, so nobody is stopped by it. A note that is wrong too often would teach readers to skip all notes; the limits of five files and one line for each branch keep it short.
- **Tasks**: `task_08_concurrent_work.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`78880c6f`). `feature/land-drops-rust-target` has landed. Two unmerged branches of other sessions, `feature/merged-target-sweep` and `feature/clean-plugin-installs`, change `CHANGELOG.md` and `scripts/verify.sh`, which only Task 10 changes here. Their changes are small and lie in other places of these files; the base is taken over before each review. No other epic is in flight: the cards in `.devtool/features/` belong to two follow-up epics and are in the backlog or done.
- **Downstream Callers**:
  - `check_preflight`: `package_epic.py`, `lifecycle_runner.py` and the runner start readiness and read its exit code and lines; no program reads the text behind the name of a sub-check.
  - `format_compact_output`: `main` of `verify_polyglot_registry.py` only.
  - `_format_quota_reset_hint`: `evaluate_provider_quota` only. `evaluate_provider_quota`: the runner and `dev_config.py`.
  - `_excluded_author_families`: two calls in the runner and `tests/test_mrtr_cross_family_routing_integration.py`. `excluded_review_families`: `critic_review.py` and `tests/test_mrtr_audit_and_fallback_integration.py`. `design_families`: the runner and `tests/test_dtrp_critic_core_unit.py`.
  - `rounds_in`: the runner in many places, among them `check`, `triage` and `review-report`.
  - `normalize_case_name`: `check_bdd_traceability.py`, `check_task_contract.py` and `result_reports.py`.
  - `run_row`: `run_task_checks.py`; `classify` of `prove_epic_tests.py`: the same file.
  - `check_epic_file_conflicts`: `analyze_epic_conflicts` and `promote_epic_tasks`; the second must not change.
- **Pinned outputs found before BDD authoring**:
  - `tests/test_mrtr_config_and_limits_integration.py` and `tests/test_dtrp_model_family_and_critic_priority_integration.py` hold the sentence "load-bearing epics will fail closed with exit 3".
  - `tests/test_mrtr_cross_family_routing_integration.py` calls `_excluded_author_families` and unpacks two lists.
  - `tests/test_erif_runner_isolation_and_preflight_integration.py` holds `resets=15:00 (2h 10m)`, and `tests/test_erif_e2e_acceptance_integration.py` holds the token `resets=` in skill texts. Both forms stay.
  - `tests/test_vlh_host_gate_and_contract_warn_integration.py` reads R1 lines of the design check.
  - `tests/test_gpr_pre_review_receipt_integration.py`, `tests/test_tto_external_review.py` and `tests/test_vint_audit_and_flag_integration.py` read sections of the audit by their names, so the new section is added and no name changes.
  - `D/test_concurrent_epic_backlog.py` and `tests/test_multi_epic_governance_acceptance.py` hold the first line of `check-conflicts`.
  - `tests/test_dtrp_docs_contract_integration.py` and `tests/test_mrtr_docs_and_stage1_pointer_integration.py` read the skill texts that Task 09 corrects.
  - `tests/test_erif_scope_and_revision_integration.py` holds in two tests that findings below `## Summary` and `## Findings` belong to the round. Task 05 changes three lines of its fixtures to headings of level three (`[SE-13]`).
  - `tests/test_gpr_task_checks_integration.py` holds a Vitest command among those that ask for a repeated run. Task 06 removes it (`[SE-16]`).
  - `tests/test_vint_prove_classification_integration.py` holds an empty detail for a compile error of Cargo. Task 07 changes this one line.
  - `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered in `scripts/verify.sh`, so only Task 10 runs it.
- **Static baseline on `main`** (the `TIER-B` rows are scoped to it): `ruff check` and `mypy --ignore-missing-imports --follow-imports=silent` pass on every file that a task names. `ruff format --check` already fails on `run_external_review.py`, `critic_review.py` and `lifecycle_runner.py`. They are left out of the format check only, and a task must not reformat them.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/gate_message_truthfulness/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-epic-checks.xml tests/test_gmt_readiness_integration.py tests/test_gmt_gate_logs_integration.py tests/test_gmt_task_checks_integration.py tests/test_gmt_red_kind_integration.py tests/test_gmt_concurrent_work_integration.py -> build/test-results/gmt-epic-checks.xml
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-epic-reviews.xml tests/test_gmt_quota_reset_integration.py tests/test_gmt_excluded_families_integration.py tests/test_gmt_review_record_integration.py tests/test_gmt_texts_integration.py tests/test_gmt_end_to_end_integration.py -> build/test-results/gmt-epic-reviews.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| Readiness and its sub-checks (Unit 1) | Task 01 | `tests/test_gmt_readiness_integration.py` |
| Gate runner, its logs and its compact output (Unit 2) | Task 02 | `tests/test_gmt_gate_logs_integration.py` |
| Quota data of four providers and the text for the reader (Unit 3) | Task 03 | `tests/test_gmt_quota_reset_integration.py` |
| HLD, persona bindings, runner, critic module, configuration tool (Unit 4) | Task 04 | `tests/test_gmt_excluded_families_integration.py` |
| Review record and its readers, quota check for reviews (Unit 5) | Task 05 | `tests/test_gmt_review_record_integration.py` |
| Task text, test reports and the design check (Unit 6) | Task 06 | `tests/test_gmt_task_checks_integration.py` |
| Test runner output, evidence, brief, audit, proof (Unit 7) | Task 07 | `tests/test_gmt_red_kind_integration.py` |
| Git branches, worktrees, plans and the task board (Unit 8) | Task 08 | `tests/test_gmt_concurrent_work_integration.py` |
| Skill texts (all units) | Task 09 | `tests/test_gmt_texts_integration.py` |
| Registration, change log, end-to-end acceptance | Task 10 | `tests/test_gmt_end_to_end_integration.py` |

## Verification Environment

- **Data Isolation**: every test sets `HOME` and `REAL_HOME` to a folder under `tmp_path`. The autouse fixtures of `tests/conftest.py` set `D3NEXUS_LOCK_DIR`, `D3NEXUS_WORKER_DIR` and `D3NEXUS_AGY_POOL_HOME`, and put the guard for the keychain tool first on `PATH`. Each repository of a test is a new git repository under `tmp_path`, with its own user name and with `GIT_CONFIG_GLOBAL` set to `/dev/null`.
- **Quota data**: tests replace the fetcher, the agent pool, the program lookup and the launcher through the hooks of the runner module, or give the function a dictionary. No test asks a provider.
- **Dates in git**: a test sets the age of a commit through `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`, relative to the current time. No test waits.
- **Test runners**: Cargo, Flutter, Swift and Gradle are stub programs that print recorded text. No test compiles.
- **Processes**: a test ends every process that it starts by its own process number, also when an assertion fails.
- **Forbidden live stores**: `~/.d3nexus/` of the host, the profile folders under `antigravity_homes/`, every real keychain, port `8765`, and the ledgers of the kit repository.
- **Live-Store Sentinel**: the guard of `tests/conftest.py` fails a test that calls the keychain tool.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites.

## Comprehensive BDD Scenario Coverage

The 48 adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `GMT-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`). The table in [Kanban Tasks Breakdown](#kanban-tasks-breakdown) assigns each of them to exactly one task. The checklist of Role 1.0 maps to them like this:

| Item of the checklist | Scenarios |
|---|---|
| A failing test first for each observation | The RED rows: `GMT-HP-01` (2525), `GMT-HP-02` (2558), `GMT-HP-03` (2564), `GMT-FR-02` (2467), `GMT-HP-05` (2475), `GMT-HP-07` (2235), `GMT-EC-09` (2530), `GMT-HP-08` (2545), `GMT-HP-09` (2132), `GMT-ST-06` (2187), `GMT-EC-10` (2576), `GMT-ST-04` (2579) |
| No false alarm | `GMT-EC-08`, `GMT-EC-09`, `GMT-FR-05` |
| Table of reset hints for four providers | `GMT-EC-03`, `GMT-EC-04` |
| Temporary repository for git branches | `GMT-EC-13`, `GMT-EC-14`, `GMT-HP-09` |
| Load failure is weak evidence | `GMT-AR-05`, `GMT-ST-05` |

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2525 | resolved | |
| 2558 | resolved | |
| 2564 | resolved | |
| 2467 | resolved | |
| 2475 | resolved | |
| 2235 | partial | The warning can be ignored. A task whose tests hold no scenario id at all is found only by the done gate. |
| 2530 | resolved | |
| 2545 | partial | A test file that changes after RED is not reported on its own. |
| 2132 | partial | Work on another machine that was not fetched stays invisible. |
| 2187 | resolved | |
| 2576 | resolved | |
| 2579 | resolved | |

## Rollout Strategy and Mitigation

1. **The epic branch starts from local `main`** at the commit that holds these documents, behind `78880c6f`.
2. **Waves**: six waves with at most two tasks each. The tasks of one wave share no file. The edges from Task 02 to Task 03, from Task 01 to Task 06 and from Task 07 to Task 08 only pair the tasks. Tasks 03, 04 and 05 change the runner one after another.
3. **The branch stays short-lived.** The Orchestrator compares the base before each wave and takes it over before the Pre-Review Gate and before Gate 4, because other sessions change the runner, the contract check, `dev_config.py` and the gate runner often.
4. **The epic runs on the code it changes.** The installed kit, version 1.49.0, runs the reviews of this epic with the old messages.
5. **What users notice**: other texts, one more warning in readiness for about one task in eighteen, and notes about branches in `check-conflicts`. No exit code changes, except that a review record with a section after its last round is no longer read as undecided.
6. **Older evidence and records** stay valid. A record without `red_kind` is not counted as a load failure.
7. **After landing, by Role 2.1**: `d3nexus obs-close-epic gate_message_truthfulness --base main`, and tick Epic E in the open-work checklist.
8. **Rollback**: each task lands as its own commit. Reverting Task 04 needs the revert of Task 05 first, because both change the same functions of `critic_review.py` and `dev_config.py`. Task 09 has to be reverted together with the task whose command it names. There is no data migration.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_readiness_messages.md) | 1 | R1 quotes the number of problems, the first one and the command | GMT-HP-01, GMT-EC-01, GMT-ST-01, GMT-AR-01 | standard |
| [Task 02](task_02_gate_logs.md) | 1 | No lookup of an old log by its file name | GMT-HP-02, GMT-EC-02, GMT-FR-01 | standard |
| [Task 03](task_03_quota_reset.md) | 2 | One reset hint for each quota window below its limit, for four providers | GMT-HP-03, GMT-EC-03, GMT-EC-04, GMT-AR-02 | standard |
| [Task 04](task_04_excluded_families.md) | 3 | `author_families` with sources; `review --epic`; exit code 3; warning for a chosen reviewer | GMT-HP-04, GMT-EC-05, GMT-EC-06, GMT-ST-02, GMT-AR-03, GMT-FR-02, GMT-FR-03 | full |
| [Task 05](task_05_review_record.md) | 4 | A round ends at a level-two heading in every reader and writer (LCD-1); `quota-check --review` | GMT-HP-05, GMT-HP-06, GMT-EC-07, GMT-ST-03, GMT-AR-04, GMT-FR-04, GMT-FR-07 | full |
| [Task 06](task_06_task_checks.md) | 2 | Warning about ids outside TIER-C; brackets in parameters; browser tests; files that the epic created | GMT-HP-07, GMT-EC-08, GMT-EC-09, GMT-EC-10, GMT-ST-04, GMT-FR-05 | full |
| [Task 07](task_07_red_kind.md) | 3 | `load_failure` (LCD-2); `red_kind` in the evidence, brief, audit and proof | GMT-HP-08, GMT-EC-11, GMT-EC-12, GMT-ST-05, GMT-AR-05, GMT-AR-06 | full |
| [Task 08](task_08_concurrent_work.md) | 4 | Branches, worktrees and recent plans in `check-conflicts` (LCD-3); `--files`; the notes always printed | GMT-HP-09, GMT-HP-10, GMT-EC-13, GMT-EC-14, GMT-EC-15, GMT-ST-06, GMT-FR-06 | full |
| [Task 09](task_09_texts.md) | 5 | Exit code 3 as it is since 1.47.0; the new commands and rules in the skills | GMT-HP-11, GMT-AR-07 | full |
| [Task 10](task_10_registration_and_acceptance.md) | 6 | `verify.sh` section 70; `CHANGELOG.md`; one epic from the design to the audit | GMT-HP-12, GMT-ST-07 | full |

## Spec Errata

- **[SE-01] What R1 prints without a problem line**: Spec section "Unit 1". The number of problems stands only where problem lines were found. The error of the execution order is on stderr, so its line has the error text and the command and no number. A scenario without a task counts as one problem with the text `<id>: no task covers it`.
- **[SE-02] The text of a skipped capability**: Spec section "Unit 2". The gate already writes `skipped_after_failure: <capability>`. This text is part of stored results and stays.
- **[SE-03] Names and sources of the reset times**: Spec section "Unit 3". The names are `5H` and `7D`, `Argon` for the weekly pool of the Argon models, `claude5h` and `claudeWeekly` for the pool of the Claude models in Antigravity, and `monthly` for Kiro. A time at the top level of the quota data counts only for the window that it describes: 5H for Claude and Codex, the month for Kiro, none for Antigravity.
- **[SE-04] Every reader of a review record**: Spec section "Unit 5". The spec names the split and the archive of the runner. Six more readers find the rounds in their own way: one in `critic_review.py`, two in `check_tasks.py` and three in `lifecycle_runner.py`. Six writers do so too, two in the runner and four in the lifecycle runner, and would write a decision or a line of the header into the section behind the round. All get the same rule and the same rule for code fences. `_parse_finding_rows` of the lifecycle runner needs a heading `## Round <number>` before it, so texts without such a heading are read as today.
- **[SE-05] The line of pytest**: Spec section "Unit 7". The signature is the whole line `Interrupted: <number> error(s) during collection` between exclamation marks, because the shorter text can also stand in the output of a test about pytest.
- **[SE-06] The brief has a fixed sentence and a list**: Spec section "Unit 7". The evidence of a task lies in the worker slot and is often not readable where the brief is written. The brief therefore always holds the rule for rows with `red_kind`, and names the rows when it can read the evidence.
- **[SE-07] `check-conflicts --files` has no epic**: Spec section "Unit 8". It checks active tasks, branches, worktrees and plans. The order of the queue and the shared surfaces compare two epics, so they need an epic folder.
- **[SE-08] What counts as own work**: Spec section "Unit 8". The branch of the current checkout counts as own work when it is not the base. Detached worktrees whose name ends in `-proof` belong to the negative proof and are left out like review copies.
- **[SE-09] Details of `quota-check --review`**: Spec section "Unit 5". It exits 0 when at least one provider can run and 2 when none can. It cannot be combined with `--personas`. Like the check of the runner, it may renew a stored Claude login that is about to end.
- **[SE-10] One more existing test changes**: Spec section "Existing Tests That Change". `tests/test_mrtr_cross_family_routing_integration.py` calls the function of the runner that the common function replaces.
- **[SE-11] The rule of D2 leaves out finished tasks**: Spec section "Unit 6". A task that is done has passed the done gate. A TIER-C row that runs the folder of a test file counts as running the file.
- **[SE-12] The parallel session has landed**: Spec section "Dependencies and Risks". `feature/land-drops-rust-target` is part of the base (`78880c6f`).
- **[SE-13] An earlier decision is changed**: Spec section "Unit 5". `ERIF-EC-05` of the epic `external_review_isolation_and_failover` decided that a level-two heading inside a round never ends it. The approved rule of this epic is the opposite. The documents of the finished epic stay as they are; two of its tests get headings of level three in Task 05. The section "Existing Tests That Change" does not name their file.
- **[SE-14] The report of the runner decides**: Spec section "Unit 7". The spec names one line for each runner. A test can print this line itself, so the rule asks for the form in which the runner reports a file that did not load, or for the absence of every line that a started test leaves. Role 1.0 chose this on 2026-12-26 after round 2 of the Principal Review. After round 3 the rule for Node compares the name with the place that Node reports, and Role 1.0 decided to go on without a fourth round, because the tests of Task 07 and the review of the code check the rule again. A test that prints the whole report is not told apart. `tests/test_vint_prove_classification_integration.py` holds the empty detail of the negative proof and changes in Task 07; the section "Existing Tests That Change" does not name it.
- **[SE-15] Worker slots of other epics**: Spec section "Unit 8". `checkout_roots` leaves out all worker slots, so the new function reads the list of worktrees itself. Other callers of `checkout_roots` do not change.
- **[SE-16] The command goes before the imports**: Spec section "Unit 6". The approved order says that a file which another test runner runs is no browser test. `GPR-FR-13` of an earlier epic holds the opposite for one of its thirteen commands, a Vitest run of a file that imports Playwright. Task 06 removes this one command from the test. The section "Existing Tests That Change" does not name its file.
- **[SE-17] Section 70 of the full check**: Spec section "Dependencies and Risks". Another session took section 69 of `scripts/verify.sh` while this epic was running, so Task 10 registers its suites in section 70.
- **[SE-18] Files that a command leaves out**: Task 06 says that a command with an option such as `--ignore` does not run every file. After the second review this is judged for each file: the command runs every planned file but those that the value covers. `--rootDir`, `--roots` and `--projects` of Jest name a working folder like `--root`.
- **[SE-19] A second limit of the Node rule**: Spec section "Unit 7". A started Node test that prints a stack beginning with `SyntaxError:` and then ends the process itself with exit code 1 leaves the same report as a file that did not load, so it is marked too. The mark only informs, and the row passes as before.
- **[SE-20] The new audit section stands in the reference**: Spec section "Unit 7". `gate4-semantic-integrity.md` lists the sections of the audit in order, so Task 09 names `RED by load failure` there. The first item of the section speaks about several rows, so it says `a test file did not load` and not `the test file did not load`; a fix commit after the merge of Task 07 changes these words.
- **[SE-21] A provider of an unknown family**: Task 04 gives two sentences that are false when the priority also holds a provider whose model has no known family. After the second review the warning says that no provider `is known to be outside` the family of the design model, and the note speaks about providers `with a known family`.
- **[SE-22] No case for Ollama**: Spec section "Unit 5". The design gave `quota-check --review` a line `ollama: not metered`. `review.provider_priority` refuses `ollama`, so the line could never appear; the scenario `GMT-HP-06` and the contract of Task 05 no longer name it. The command prints the skip reasons without the names of pool profiles.
- **[SE-23] The page of a round in the dashboard**: Spec section "Unit 5". The dashboard lost the raw output of a round, because its reader left out the lines of a code fence. With the common rule the page shows it. The fields of the header are now read from the round without its fences, or a quoted record would change them; `tasks_server.py` joins Task 05 for this.
- **[SE-24] Paths of `check-conflicts --files`**: Spec section "Unit 8". Paths such as `./src/app.py`, `src/` or an absolute path gave `0 conflicts`, although a branch changes the file. After the first review of Task 08 each path is made relative to the root of the repository, a folder counts with its own name and everything below it, a link also counts with the place it points to, and a path outside of the repository is a usage error. A folder without a `.git` entry is left out, because git would answer there for another checkout, and so is a bare repository, which has no files.
- **[SE-25] Scripts without their neighbours**: Spec section "Unit 8". The runner also starts copies of `skills/dev-implementation` that have no `scripts/` folder beside them. `sync_task_status.py` keeps working there; the checks that need a missing module say so in a note.
- **[SE-26] The text of a failed quota check**: Spec section "Unit 5". `quota-check --review` prints only `quota check error` for every provider, not only for `agy`, because the text of an error can hold a path or an address.
- **[SE-27] No list of sections in the full check**: Spec section "Testing Strategy". `GMT-ST-07` asked that the usage text and the list of suites in `scripts/verify.sh` agree on the last section. The usage text never named sections, and such a check would fail for every later section, so the clause is removed.

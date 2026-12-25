# Gate Parity, Round 2 High-Level Design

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

- **Epic name**: `gate_parity_round2`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Gate Parity, Round 2 Design](2026-12-25-gate-parity-round2-design.md)
- **Change kind**: feature
- **Design model**: `claude-opus-5-6`

## Background

The lifecycle has several gates, and each one checks less than the next. A failure therefore shows up at the last gate, after the tasks and the review rounds are paid for. In two projects, 47 of 62 failed final gates failed first on a check that had not run before the review.

This epic moves those checks forward. The base branch is tested before the first task, the full profile runs before the first reviewer, and the rules that the final gate applies to scenario IDs and browser tests apply when a task is accepted. It also repairs the places where a check refuses correct work, and adds three missing routes to the texts. The source spec holds the evidence and the three decisions of Role 1.0 (D1 = 3, D2 = 1, D3 = 2).

## Goals and Non-Goals

### Goals

1. **The base is tested first**: `d3nexus base-gate` runs the `epic` profile on the base code at most once in seven days, and a red check without an owner stops the epic at Gate 2 or before Wave 1.
2. **The gate before the review is the full gate**: a review without code changes leads to Gate 5 without a second run. The command that completes the receipt checks the review and the audit itself.
3. **The design asks four more questions**: exact file sets, old values of a rule, the scope of a check, and the fairness of a comparison.
4. **One scenario ID, one test**, already at the done gate of the task.
5. **A new or changed Playwright spec runs three times** in a row of its task that runs Playwright, and `(delete)` marks a file that a task only removes.
6. **A new package grounds its own files.**
7. **Three routes in Stage 3**: a new `(amend)` bullet, a contract acknowledgement between RED and verify, and a blocker that contradicts a frozen fact.
8. **`verify-tier` says when the base has moved.**

### Non-Goals

- No change to the `pr` profile, to `run_before_review` or to any project's manifest.
- No automatic repair of a red base, and no list of known failures that the final gate would accept.
- No detection of flaky tests outside Playwright specs.
- No proof that a repeating row really ran Playwright. The repeat rule reads the row as text, so that an author does not forget to repeat a spec. It does not defend against a row that is written to deceive it.
- No change to how `(new)` files of an earlier task ground the files of a later one.
- No script that judges whether a workspace-wide check fits its task, or whether an experiment is fair. Observations 2489, 2496 and 2498 are resolved by rules in text.
- No change to the number of review rounds.

## Findings Verified Before Design

Line numbers refer to `main` at `0689f829`. A throwaway prototype of all eight units, built on `cb2a778b`, ran against 328 existing test files; it is not part of the epic. After Principal Review it was moved to `70106680` and changed with the design, and the suites of the changed functions ran again. Every statement in `bdd_scenarios.md` was observed on it.

### Finding 1: A Complete Receipt Already Means "Reviewed"

The spec lets the Pre-Review Gate mark the receipt `gate4_complete`. Three readers take that flag as "passed, review included": `_is_gate4_receipt_certified_for_head` (`sync_task_status.py:1796`), `_has_valid_post_rebase_receipt` (`integrate_branch.py:734`) and the receipt check at `lifecycle_runner.py:8519`. With the flag set early, an epic could be closed or landed before its review. The Pre-Review Gate therefore sets a mark of its own (`[SE-01]`).

A mark alone is not enough. The rebind command is public and looks neither at the review nor at the audit, and `--mark-gate4-complete` would accept the `epic` receipt that this gate now writes. One command and no other may therefore turn the mark into a final receipt, and it runs both checks itself (`LCD-3`). Principal Review found the first path, and the check of that finding showed the second.

### Finding 2: The Quality Runner Overwrites the Receipt

A run of the `epic` profile writes `build/quality/gate4_receipt.json`, and a failing run deletes it. A base run in an epic worktree would replace or remove the receipt of the epic. `base_gate.py` saves the bytes before the run and restores them after it.

### Finding 3: No Command Tells a Playwright Spec From Another Test

`a.spec.ts` can belong to Playwright, Vitest or Jest. The file name does not decide it, and a spec often imports `test` from a fixture file of the project. The check reads three signals: the row that runs the spec, the import (direct, or through one file of the project), and the specs with the same ending in the same folder (`[SE-05]`). A row counts only when its command runs `playwright test`. The task files of the web project use four forms: `npx playwright test`, `npm exec` with a prefix, `node` with the file `@playwright/test/cli.js`, and the wrapper `run_web_e2e.py`. The wrapper and the kit's `run_playwright_harness.py` share one rule: the command to run stands behind `--test-cmd`, and without this option they stop with an error. The check therefore accepts a closed list of command forms and refuses every other command. It does not search the arguments for the words `playwright test`, because a script that ignores them would then count. It does not skip an option that it does not know, because the option could take the word `playwright` as its value. The list needs `--` behind `npm exec`: a run of npm 11.8.0 showed that npm reads `--repeat-each=3` as an option of its own without it, so Playwright never gets the option. Of 51 finished tasks in one web project that touch Playwright specs, 50 have no repeating row, so the rule does not apply to epics past Gate 2.

### Finding 4: A Task Cannot Say That It Deletes a File

The bullet grammar of `Allowed files` knows `(new)` and `(amend)`. A deleted file that is listed today is expected in the `TIER-B` row and needs an anchor, although it is gone when the row runs. The marker `(delete)` ends both.

### Finding 5: What the Existing Tests Pin

Five test files hold assertions that contradict the approved design. The list is `[SE-06]`. Other failures of the sweep also occur on the unchanged `main` of a clean clone: `tests/test_execution_infra_acceptance.py`, `tests/test_fpg_english_only_and_ownership.py`, `tests/test_check_tasks_server.py` and `test_refresh_session.py`. No Verification row of this epic runs these four. The `REGRESSION` rows of all tasks ran once on a clean clone of `main` at `a908fbb3`, without the suites that this epic adds. They pass, with one exception: a test of `tests/test_fam_runner_arbiter.py` fails when another runner suite runs before it in the same process, so that file has a row of its own.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01, task_02)"]
        BASE["base_gate.py: run, show, store"]
        EVID["result_reports.py, task_contract.py: one ID one test, contract sync, line ranges"]
    end

    subgraph W2["Wave 2 (task_03, task_04)"]
        MARK["verify_polyglot_registry.py: mark before the review, finalize after it; review needs an epic receipt"]
        TASKS["check_task_contract.py: repeats, (delete), new package"]
    end

    subgraph W3["Wave 3 (task_05, task_06)"]
        RUN["lifecycle_runner.py: base gate before Wave 1, full gate before the review"]
        READY["R11, base_behind, result stored at landing"]
    end

    subgraph W4["Wave 4 (task_07)"]
        TEXTS["20 text files"]
    end

    subgraph W5["Wave 5 (task_08)"]
        ACC["verify.sh section 66, CHANGELOG, end-to-end acceptance"]
    end

    BASE --> MARK
    EVID --> TASKS
    BASE --> RUN
    MARK --> RUN
    BASE --> READY
    TASKS --> READY
    RUN --> TEXTS
    READY --> TEXTS
    TEXTS --> ACC
```

One epic after this change:

```mermaid
sequenceDiagram
    participant O as orchestrator
    participant B as base_gate
    participant G as gate4-verifier
    participant Q as quality receipt
    participant R as reviewer
    participant L as integrate_branch
    O->>B: run on the base code, before Wave 1
    B-->>O: PASS, RED with owner, or UNKNOWN: go on
    Note over O: waves
    O->>G: Pre-Review Gate, profile epic
    G->>Q: PASS, then pre_review_complete
    O->>R: review, round 1 needs the epic receipt of HEAD
    alt only metadata changed
        O->>Q: finalize-pre-review
        Q->>Q: review decided, audit passes
        Q-->>O: gate4_complete on the new HEAD
    else code changed
        O->>G: Gate 4 in full
        G->>Q: PASS, then gate4_complete
    end
    O->>L: land after Gate 5
    L->>B: store the receipt as the result of the new base
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Base gate | `skills/quality_check/resources/scripts/base_gate.py`, `d3nexus base-gate` | `run_gate`, `read_state`, `judge`, `check_owners`, `store_from_receipt`; store `<git common dir>/d3nexus/base-gate/<code key>.json` with a lock file `<code key>.lock` beside it |
| Receipt marks | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | `mark_gate4_complete_on_receipt(pre_review=)`, `--mark-pre-review-complete`; `finalize_pre_review_receipt`, `--finalize-pre-review --epic-dir`; `rebind_gate4_receipt_if_code_unchanged` for complete receipts only |
| Review entry | `skills/dev-implementation/resources/scripts/run_external_review.py` | `_has_passing_receipt`: profile `epic` only |
| Runner | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `_base_gate_stop`, `run_gate4(pre_review=)`, `_try_fast_path_gate4_rebind`; halt reason `BASE_GATE_RED` |
| Evidence rules | `skills/dev-implementation/resources/scripts/task_contract.py`, `result_reports.py` | `duplicate_cases` in condition 6, `CONTRACT_SYNC_FILE` in condition 5, condition 10 for `(delete)`, `ExistingTestChange.base_lines` |
| Task-list checks | `skills/dev-implementation/resources/scripts/check_task_contract.py` | `check_delete`, `_grounded_new_claims`, `check_playwright_repeats`, `_playwright_args`, `_wrapped_command` |
| Readiness | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `check_base_gate` (`R11`) |
| Integration | `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` | `base_behind` of `verify-tier`, `store_base_gate` after `land` |
| Texts | `skills/dev-implementation/references/entry-point-and-resume.md#base-gate` | The meaning of each `BASE_GATE:` line and the reaction to it |
| CI registry | `scripts/verify.sh` | Section `"66"` entries in `SUITES` |

Troubleshooting: `d3nexus base-gate show` prints the stored state and the reason for `UNKNOWN`. A red check that came from a flaky test is run again with `run --force`. `receipt_profile_not_epic` or `no passing epic quality receipt for HEAD` means that the gate before the review ran with the `pr` profile. `gate4_incomplete` on a rebind means that the receipt is not final: after a review use `--finalize-pre-review`, which gives the same reason when the mark is missing. `pre_review_receipt` means that `--mark-gate4-complete` met the receipt of the gate before the review. `review_missing`, `review_check_failed` and `audit_epic_failed` come from the two checks of `--finalize-pre-review`; run the named script to see its findings. `base-gate: waiting for a run of the same code` is no hang: another worktree runs the checks, and its result will be used. `condition 6: ... duplicate scenario ID` names both tests, and `condition 10` names the file that a task promised to delete.

## Module Contracts and Interfaces

The full contracts are in the tasks. This is the surface that more than one task uses:

1. **`base_gate.BaseState(status, red=(), detail="", finished_at=0.0)`** (`task_01`): `status` is `pass`, `red`, `unknown`, `not_evaluated` or `not_configured`; `red` holds sorted `<provider>:<capability>` names; `finished_at` is the time of a stored result.
2. **`base_gate.run_gate(root, base, *, force=False) -> BaseState`**, **`read_state(root, base, *, now=None)`** and **`resolve_base(root, explicit)`** (`task_01`): used by the runner (`task_05`) and by readiness (`task_06`). They raise `RuntimeError` or `OSError` when the base cannot be read. `run_gate` holds the lock of the code state from the second look at the store until the result is written, so two worktrees never run the same checks at the same time. `read_state` and a landing never wait for that lock.
3. **`base_gate.judge(state, hld_text, task_stems) -> (line, problems)`** (`task_01`): the one place that prints `BASE_GATE: ...` and decides which red check has no owner.
4. **Exit codes of `base-gate`**: `0` go on, `1` a red check has no owner or an owner line is wrong, `2` the base cannot be read. `UNKNOWN` and `NOT_CONFIGURED` exit `0`.
5. **Receipt keys** (`task_03`): `pre_review_complete: true` is set by `--mark-pre-review-complete` and grants nothing alone. Only `finalize_pre_review_receipt(repo_root, *, epic_dir, base_ref, target_sha="")` turns it into `gate4_complete` and `gate4_completed_at`, after the checks of a rebind, `run_external_review.py check` and `audit_epic.py --require-proof`. The runner (`task_05`) calls this function, and a person or an agent uses `--finalize-pre-review --epic-dir <name>`.
6. **`LifecycleRunner.run_gate4(pre_review=False)`** and **`_build_gate4_verifier_prompt(attempt_num, pre_review=False)`** (`task_05`): the parameter replaces `profile`. The two briefs differ only in ` --critic-not-due` and the attempt number.
7. **`result_reports.duplicate_cases(cases) -> str | None`** (`task_02`): the one rule for the done gate and for `check_bdd_traceability.py --results`.
8. **`AllowedPath.delete`** (`task_04`): last field with the default `False`, so every existing constructor call stays valid.
9. **Messages that a caller may match**: `BASE_GATE: PASS`, `BASE_GATE: RED <checks>`, `BASE_GATE: UNKNOWN (<reason>)`, `BASE_GATE: NOT_CONFIGURED (<reason>)`, `base-gate: stored`, `base-gate: no complete receipt`, `base-gate: a run for the code of <base> is in progress`, `base-gate: a newer result is stored`, `R11 NOTE`, `R11 FAIL`; and the reasons `gate4_incomplete`, `pre_review_receipt: ...`, `review_missing`, `receipt_changed`, `review_check_failed: exit <n>` and `audit_epic_failed: exit <n>`.

## Least-Confident Decisions

### LCD-1: The Base Result Predicts the Final Gate for Seven Days

- **Assumption**: A check that passes on the base code today still passes on the same code within a week, and a check that fails there also fails at the final gate of an epic that does not touch it.
- **If wrong**: A dependency scan turns red in between, and the epic learns it at the Pre-Review Gate as today. In the other direction a flaky check stops an epic that is fine; the output names the check, and `run --force` clears it. No gate takes the result as evidence, so no wrong pass can land.
- **Tasks**: `task_01_base_gate.md`, `task_05_runner_order.md`, `task_06_readiness_and_landing.md`

### LCD-2: A Script Can Recognise a Playwright Spec

- **Assumption**: A spec is Playwright's when a `playwright test` row names it, when it imports `@playwright/test` itself or through one file of the project, or when a spec with the same ending in the same folder does.
- **If wrong**: A spec of another runner is asked for `--repeat-each`, first seen as a readiness failure at Gate 2 that names the file. In the other direction a spec with two levels of fixtures passes unrepeated, which is the state of today. A row is also refused when its command has none of the accepted forms, such as `npm run`, `pnpm`, `yarn` or a wrapper without `--test-cmd`. No finished task runs Playwright through `pnpm` or `yarn`. The finding names the file and the page with the accepted forms, and the row can carry one of them. In the other direction, a script that takes `--test-cmd` and does not run the command is believed, and so is an option of `playwright test` that selects no test; the Non-Goals leave both out. The first case has no bypass; the fix is a change of `_is_playwright_spec`.
- **Tasks**: `task_04_task_list_checks.md`

### LCD-3: Two Marks on One Receipt Keep the Review Honest

- **Assumption**: No reader treats `pre_review_complete` as passed, and only `--finalize-pre-review` turns it into `gate4_complete`. That command runs the review check and the audit itself, and it takes a review as present only when the audit neither reports `review-missing` nor `critic-missing`. The rebind and `--mark-gate4-complete` refuse the receipt.
- **If wrong**: A receipt becomes final although no review of its code was decided. The audit then still prints `HUMAN_READ_REQUIRED: yes` with the reason `review-missing`, which is the first line of the Gate 5 prompt. A record that somebody writes by hand passes the check, as it passes the audit today. A new `epic` run with `--mark-gate4-complete` behind it looks at no review either; this is Gate 4 as it is today, whose verifier runs the audit first and quotes that line. `GPR-AR-03` and `GPR-FR-12` hold the refusals, and `GPR-ST-03` holds that no reader accepts the receipt earlier.
- **Tasks**: `task_03_pre_review_receipt.md`, `task_05_runner_order.md`, `task_07_skill_texts.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`0689f829`); no other epic is in flight. Since then `main` has only gained the documents of this epic. The branch `fix/epic-closure-guard` landed in `0689f829` after the prototype was built. It changed four files of this epic: `integrate_branch.py` (`task_06`), the finishing `SKILL.md` (`task_07`), and `scripts/verify.sh` and `CHANGELOG.md` (`task_08`). It takes section `65` of `verify.sh`, so this epic takes section `66`. Both changes were combined in a scratch clone. The text patch applies on top of it, and `cmd_land` needs one conflict resolved, where both sides add a key to the result (`warnings` and `base_gate`; keep both). The landing probes of this epic and the 91 tests of `tests/test_epic_closure_guard.py` and `test_integrate_branch.py` pass on the combination.
- **Downstream Callers**:
  - `mark_gate4_complete_on_receipt`, `rebind_gate4_receipt_if_code_unchanged`: `lifecycle_runner.py`; `tests/test_vint_gate4_binding_integration.py`, `tests/test_vlh_rebind_critic_metadata_integration.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_dtf_receipt_reuse_integration.py`.
  - `_has_passing_receipt`: only `run` of the same script; through it, `tests/test_g4t_pre_review_gate.py` and `tests/test_erif_e2e_acceptance_integration.py`.
  - `run_gate4`, `_build_gate4_verifier_prompt`: `tests/test_dtrp_runner_critic_and_reports_integration.py`, `tests/test_pcb_runner_integration.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fpg_runner_personas.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_lifecycle_runner.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_urc_lifecycle_runner_review_config.py`; through `run()`, `tests/test_g4t_pre_review_gate.py`.
  - `evaluate_done_gate`, `parse_allowed_files`, `existing_test_modifications`: `run_task_checks.py`, `sync_task_status.py`, `audit_epic.py`, `check_epic_readiness.py`, `lifecycle_runner.py`.
  - `ID_SHAPE`: `sync_task_status.py:60` and `check_epic_readiness.py:596` read it from `check_bdd_traceability`, so the name stays importable there.
  - `cmd_verify_tier`, `cmd_land`: `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `tests/test_rsdh_orchestration.py`.
- **Pinned outputs found before BDD authoring**:
  - The RED rows of the finished epic `gate4_throughput` name tests of `tests/test_g4t_pre_review_gate.py`, so amended tests keep their function names.
  - `tests/test_phase3_watchdog_se12_and_c7.py:1207` holds `skills/dev-lifecycle/SKILL.md` to 2495 words; the edited file has 2493.
  - `tests/test_dtrp_design_risk_consumers_integration.py` pins a phrase of `principal-review-rules.md`; the edited sentence keeps it.
  - `rules/CRITICAL_RULES.md` is held to 8192 bytes and 1000 words; the edited file has 8192 and 972. `skills/dev-implementation/SKILL.md` is held to 4470 words and gets 4394.
  - `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered in `scripts/verify.sh`. The new suites are registered in `task_08`, so only that task runs this file.
  - `compute_execution_order.py`, `estimate_heartbeat.py`, `resolve_task_quality_plan.py` and `_stack_lifecycle_registry.py` read the bullets of `Allowed files` with patterns of their own. They were tried with `(delete)` and need no change.
- **Static baseline on `main`** (the `TIER-B` rows are scoped to it): `ruff check`, `ruff format --check` and `mypy` pass on every file that a task names, except `ruff format --check` on `run_external_review.py` and `lifecycle_runner.py`. These two are left out of the format check only, and a task must not reformat them.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/gate_parity_round2/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-epic.xml tests/test_gpr_base_gate_integration.py tests/test_gpr_evidence_rules_integration.py tests/test_gpr_pre_review_receipt_integration.py tests/test_gpr_task_checks_integration.py tests/test_gpr_runner_order_integration.py tests/test_gpr_readiness_and_landing_integration.py tests/test_gpr_docs_contract_integration.py tests/test_gpr_end_to_end_integration.py -> build/test-results/gpr-epic.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| `d3nexus base-gate`: run, show, store file, lock, owners (Unit 1) | Task 01 | `tests/test_gpr_base_gate_integration.py` |
| Duplicate scenario ID at the done gate, contract acknowledgement, line ranges in the audit (Units 4 and 7) | Task 02 | `tests/test_gpr_evidence_rules_integration.py` |
| `--mark-pre-review-complete`, `--finalize-pre-review`, review entry (Unit 2) | Task 03 | `tests/test_gpr_pre_review_receipt_integration.py` |
| Playwright repeats, `(delete)`, new package (Units 5 and 6) | Task 04 | `tests/test_gpr_task_checks_integration.py` |
| Order of the runner: base gate, full gate, review, completed receipt or Gate 4 (Units 1 and 2) | Task 05 | `tests/test_gpr_runner_order_integration.py` |
| `R11`, `base_behind`, result stored at landing (Units 1 and 8) | Task 06 | `tests/test_gpr_readiness_and_landing_integration.py` |
| Skill texts and rules (all units) | Task 07 | `tests/test_gpr_docs_contract_integration.py` |
| Registration, change log, end-to-end acceptance | Task 08 | `tests/test_gpr_end_to_end_integration.py` |

## Verification Environment

- **Data Isolation**: every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. The autouse fixture of `tests/conftest.py` sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR`. Each repository of a test is a new git repository under `tmp_path`, so the store `d3nexus/base-gate/` of a test lies in the common directory of that repository. `tests/gpr_support.py` (`task_01`) builds these repositories for four suites.
- **Quality checks**: the checks of a test registry are short Python commands. Tests set `D3NEXUS_HOST_LOAD_MAX=0`, `D3NEXUS_HOST_MEMORY_GATE=0` and `D3NEXUS_HEAVY_QUALITY_SLOTS=0`, so that the load of the host decides nothing. Only the busy-host case sets a limit of its own, together with a lock folder under `tmp_path`.
- **Reviewers and agents**: a reviewer is the stub that `tests/test_g4t_pre_review_gate.py` already uses. The runner's dispatch method is replaced. No test starts a real agent CLI.
- **Parallel runs**: the two scenarios with two processes (`GPR-ST-09`, `GPR-ST-10`) hold the first check with a flag file and wait for an observable state (the counter file, the line on stderr) with a time limit. They contain no fixed sleep that a slow host could break, and the test ends each process it started by its own id.
- **Forbidden live stores**: `~/.d3nexus/` of the host, the profile folders under `antigravity_homes/`, and the git common directory and `build/quality/` of the kit repository.
- **Live-Store Sentinel**: `GPR-AR-01` asserts that a base run in a temporary repository leaves its own receipt byte-identical and its working tree clean.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites.

## Comprehensive BDD Scenario Coverage

The 47 adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `GPR-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`). Each of Tasks 01 to 08 has one scenario per dimension, and its number is the number of the task. The others belong to these tasks: `GPR-FR-09` and `GPR-ST-09` to Task 01, `GPR-FR-12` to Task 03, `GPR-FR-10` and `GPR-FR-13` to Task 04, `GPR-FR-11` to Task 05, and `GPR-ST-10` to Task 06.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2504 | resolved | |
| 2117 | resolved | |
| 2474 | resolved | |
| 2470 | resolved | |
| 2496 | resolved | |
| 2489 | resolved | |
| 2503 | resolved | |
| 2502 | resolved | |
| 2493 | resolved | |
| 2456 | resolved | |
| 2497 | resolved | |
| 2498 | resolved | |
| 2500 | resolved | |

## Rollout Strategy and Mitigation

1. **The epic branch starts from `0689f829` or later.** `land` now refuses an epic whose tasks are all done and that nobody closed, so every fixture that lands a branch keeps its task files at `todo` or passes `--allow-open-epic`.
2. **Waves**: five waves with at most two tasks each. Tasks 03, 05, 06 and 08 use the test helpers `tests/gpr_support.py` that Task 01 creates. Task 06 uses nothing of Task 04; that edge only pairs the tasks. The pairs 01 and 02, 03 and 04, and 05 and 06 share no file. Tasks 03, 05 and 07 amend `tests/test_g4t_pre_review_gate.py` one after another.
3. **Between Wave 2 and Wave 3** the runner on the epic branch still asks for a `pr` receipt that the review refuses. Nobody runs the epic's own runner in that state, and no existing test drives both parts together.
4. **The epic runs on the code it changes**: the installed kit runs the gates of this epic. The Pre-Review Gate of this epic therefore still uses the installed texts, and the new order takes effect after the plugin is updated.
5. **Cost for other projects**: the gate before the review takes longer by the difference between the two profiles, at the median at most four minutes. An epic whose review changes code pays for two full gates. The first Stage 3 of a week waits for one base run.
6. **A base that is red today stops the next epic of that project.** That is the intent. `BASE_GATE: RED` names the checks, and Role 1.0 decides who repairs them.
7. **After landing, by Role 2.1**: `d3nexus obs-close-epic gate_parity_round2 --base main`; tick section 4 of the open-work checklist.
8. **Installed copies**: a receipt that an older kit has marked keeps its meaning, because `gate4_complete` is unchanged. An older kit ignores `pre_review_complete` and then runs Gate 4 in full. A stored base result of another kit version counts as unknown.
9. **Rollback of the code**: each task lands as its own commit. Reverting Task 01 needs the revert of Tasks 03, 05, 06 and 08 first, and reverting Task 03 that of Task 05. Stored base results are plain files and can stay.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_base_gate.md) | 1 | `d3nexus base-gate`: run, show, store file, lock, owners (Unit 1) | `GPR-HP-01`, `GPR-EC-01`, `GPR-ST-01`, `GPR-ST-09`, `GPR-AR-01`, `GPR-FR-01`, `GPR-FR-09` | `full` |
| [Task 02](task_02_evidence_rules.md) | 1 | Duplicate scenario ID at the done gate, contract acknowledgement, line ranges in the audit (Units 4 and 7) | `GPR-HP-02`, `GPR-EC-02`, `GPR-ST-02`, `GPR-AR-02`, `GPR-FR-02` | `full` |
| [Task 03](task_03_pre_review_receipt.md) | 2 | `--mark-pre-review-complete`, `--finalize-pre-review`, review entry (Unit 2) | `GPR-HP-03`, `GPR-EC-03`, `GPR-ST-03`, `GPR-AR-03`, `GPR-FR-03`, `GPR-FR-12` | `full` |
| [Task 04](task_04_task_list_checks.md) | 2 | Playwright repeats, `(delete)`, new package (Units 5 and 6) | `GPR-HP-04`, `GPR-EC-04`, `GPR-ST-04`, `GPR-AR-04`, `GPR-FR-04`, `GPR-FR-10`, `GPR-FR-13` | `full` |
| [Task 05](task_05_runner_order.md) | 3 | Order of the runner: base gate, full gate, review, completed receipt or Gate 4 (Units 1 and 2) | `GPR-HP-05`, `GPR-EC-05`, `GPR-ST-05`, `GPR-AR-05`, `GPR-FR-05`, `GPR-FR-11` | `full` |
| [Task 06](task_06_readiness_and_landing.md) | 3 | `R11`, `base_behind`, result stored at landing (Units 1 and 8) | `GPR-HP-06`, `GPR-EC-06`, `GPR-ST-06`, `GPR-ST-10`, `GPR-AR-06`, `GPR-FR-06` | `full` |
| [Task 07](task_07_skill_texts.md) | 4 | Skill texts and rules (all units) | `GPR-HP-07`, `GPR-EC-07`, `GPR-ST-07`, `GPR-AR-07`, `GPR-FR-07` | `full` |
| [Task 08](task_08_registration_and_acceptance.md) | 5 | `scripts/verify.sh` section 66, change log, end-to-end acceptance | `GPR-HP-08`, `GPR-EC-08`, `GPR-ST-08`, `GPR-AR-08`, `GPR-FR-08` | `full` |

## Spec Errata

- **[SE-01] The gate before the review sets a mark of its own**: Spec sections "Unit 2" and "Error Handling". The spec lets it mark the receipt complete. Three readers take `gate4_complete: true` as "reviewed" (Finding 1), so the gate sets `pre_review_complete: true` with `--mark-pre-review-complete`. The checks and refusal reasons are those of `--mark-gate4-complete`. The spec also names the rebind as the step after the review. A rebind looks at no review, so a command of its own does it: `--finalize-pre-review --epic-dir <name>` runs the review check and the audit, and then sets `gate4_complete`. The rebind keeps its present rule and takes complete receipts only.
- **[SE-02] A contract acknowledgement may be committed together with `.devtool/` files**: Spec section "Unit 7". The spec says "only `.agents/contract_sync.json`". `sync_contracts.py ack` is often committed with the ledger, so a commit counts when each of its files is under `.devtool/` or is that file.
- **[SE-03] A check that could not run on the base counts as red**: Spec section "Unit 1". A missing tool or a capability that is not defined ends as `BLOCKED`, and the final gate would stop on it too. Only the host reasons `host_busy`, `host_low_swap_disk` and `host_oom_guard_kill` give `UNKNOWN`.
- **[SE-04] What blocks a base run, and what a forced run keeps**: Spec sections "Unit 1" and "Error Handling". Uncommitted files under `.devtool/` do not block a run, because they are not part of the key. When a run cannot start or the host is busy, a stored result stays and is printed, also with `--force`; the reason goes to stderr.
- **[SE-05] How a Playwright spec is recognised**: Spec section "Unit 5". The spec does not define it. The three signals are in Finding 3. A `playwright test` row without a file filter counts for every spec, because it runs all of them. A command counts only when it has one of these forms, after optional variables (`env NAME=value`): `playwright test`, also with a path or a version; the same behind `npx`, with `--no-install`, `--yes` or `-y` as the only options; the same behind `npm exec --`, with `--prefix <dir>` as the only option; `node <path>/@playwright/test/cli.js test`; or one of these behind `--test-cmd` of a wrapper script. The spec and the decisions of Gate 1 ask that wrappers such as `run_web_e2e.py` count; the real script takes the command in this form. The script must exist in the repository or in the kit and must know the option. Every other command does not count, because its text cannot show that Playwright runs or that the option reaches it.
- **[SE-06] The list of existing tests that change is longer**: Spec section "Existing Tests That Change". Beside the two files listed there: `tests/test_erif_e2e_acceptance_integration.py` writes three `pr` receipts to admit a review (`task_03`); `tests/test_pcb_runner_integration.py` calls `run_gate4(profile="epic")` (`task_05`); `tests/test_vint_audit_and_flag_integration.py` pins the audit line that gains the line ranges (`task_02`). No assertion is weakened.
- **[SE-07] `(delete)` stands beside `(amend)`, and a deleted file is left out of two more checks**: Spec section "Unit 5". A pre-existing test that a task deletes still needs `(amend)` with a reason, because the existing-test lock covers deletions. A `(delete)` file is not expected in the `TIER-B` row and needs no anchor. The marker takes an exact path that git tracks, or one that another task of the epic creates. A file that only exists on disk does not count, so no task can ask for the removal of a file outside the repository or behind the `shared-contracts/` link. This replaces "neither on disk nor created by another task" in Task 04.
- **[SE-08] An unreadable base never stops the runner**: Spec section "Error Handling". When `base_gate` cannot read the base, the runner prints `BASE_GATE: UNKNOWN (<reason>)` and goes on; the command line reports the same case with exit code `2`. An epic without an HLD has no owner lines. The runner then goes on unless the base is red, because a red check without an owner always stops it.
- **[SE-09] Four `SKILL.md` files grow a little, and 20 text files change**: Spec sections "Unit 3" and "Dependencies and Risks". The four questions go to `references/` as planned. The step before Wave 1, the new mark, the command that completes it and `base_behind` have to stand where an agent acts on them: `skills/dev-implementation` (64 words more), `skills/finishing-a-development-branch` (38), `skills/quality_check` (64) and `skills/dev-lifecycle` (6). All stay within their limits. The table of commands in `README.md` gains one row.
- **[SE-10] Runs of one code state go one after another**: Spec section "Unit 1". The spec promises one run per state of the code and does not say what two worktrees do at the same time. `run` takes a lock beside the stored result, looks at the store again and then runs, so the second worktree waits and reuses the result. A forced run always runs after the one it waited for, so its result is the later one and stays. A landing does not wait: it prints that a run is in progress, or that a newer result is stored, and keeps exit code `0`. A checkout that changes during a run stores nothing.
- **[SE-11] A receipt is completed only when nothing touched it meanwhile, and a stopped base run cleans up**: Spec sections "Unit 1" and "Unit 3". The task reviews found three gaps. The review check and the audit behind `--finalize-pre-review` get 600 seconds each and then fail with `no answer after 600 s`. When the receipt changed while they ran, nothing is written and the reason is `receipt_changed`. SIGTERM and SIGHUP end `base-gate run` in order: the quality run is stopped and the receipt of the checkout is put back.

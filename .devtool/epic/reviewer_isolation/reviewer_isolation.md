# Reviewer Isolation High-Level Design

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

- **Epic name**: `reviewer_isolation`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`); the sandbox itself needs macOS
- **Depends on epic**: none
- **Source Spec**: [Reviewer Isolation Design](2026-12-25-reviewer-isolation-design.md)
- **Change kind**: feature
- **Design model**: `claude-opus-5-6`

## Background

The kit gives the code of an epic to outside models and lets them run commands. Two of the four review CLIs, Kiro and Claude, run with every permission. Their only limit is a sentence in the prompt, and the copy they work in holds the signing files of the project.

The kit also cleans up after its workers, and there it guesses. A name that ends in a number, a port number or a clean folder is taken as proof that something belongs to the kit. Worktrees, programs and ledger rows of other people were lost or at risk because of that.

This epic puts Kiro and Claude reviews into the macOS sandbox, removes known secret files before any reviewer starts, and makes each cleanup ask who uses a thing before it removes it. The source spec holds the evidence and the four decisions of Role 1.0 (D1 = 2, D2 = 1, D3 = 1, D4 = 2).

## Goals and Non-Goals

### Goals

1. **A reviewer changes nothing outside its copy**: every review by Kiro or Claude and every read-only dispatch of Kiro runs under `sandbox-exec`.
2. **Known secrets are out of reach**: secret files leave the review copy before the first reviewer starts, for all four providers. The sandbox closes the usual places for keys and logins to Kiro and Claude.
3. **No sandbox, no run**: when the sandbox cannot start, the provider is skipped, and no option changes that.
4. **A worktree in use stays**: pool cleanup, landing, `worktree-gc` and the dashboard ask the system directly before they remove one. A program that starts after this question is not seen (`LCD-2`).
5. **Only the copy of a dead review is removed as such**, and its marker proves it.
6. **Stopping the quota page stops the page**, and not the browser that shows it.
7. **Stage 4 touches one epic**: `archive-done` archives one epic, and landing keeps the ledger rows of others out of its commit.
8. **Kiro is ready only when it offers the bound model**, and the catalogue gets `gpt-5.6-sol`.
9. **Tests do not read the host**: neither its agent pool, nor its profiles, nor its keychain.

### Non-Goals

- No sandbox for agents that write code, for Codex or Antigravity, or on another system than macOS.
- No limit on the network, except for connections to this machine (`[SE-27]`), and no protection of the source code from the provider that reviews it. A sandboxed reviewer can also read the clipboard.
- No closing of the keychain exception for Claude. The spec lists what stays open under "Accepted Risk".
- No search for secrets inside files, build outputs or the output of the checks. The review record names these places.
- No change to the reviewer model that the kit ships.
- No change to the folder `<epic>-proof` of `d3nexus prove-tests`. That command still replaces whatever has this name.
- No option that removes a worktree in use.

## Findings Verified Before Design

Line numbers refer to `main` at `a731ab5a`. A throwaway prototype of all seven units was built in a scratch clone. It is not part of the epic. Every statement in `bdd_scenarios.md` was observed on it, apart from those about texts, the change log and the list of suites, which this epic still has to write.

### Finding 1: `open` Leaves the Sandbox

With the rules of the spec, a sandboxed program could run `/usr/bin/open -g -n <application>`. macOS starts the application outside the sandbox, and it wrote a file into the main checkout. Apple events, `launchctl` jobs and the sockets of Docker, tmux and the SSH agent hand over work in the same way. The rules now deny all of them (`[SE-01]`). The hand-made sandbox of the last epic has this gap, so no Kiro review may use it again.

### Finding 2: Removed Variables Could Be Read Back

The spec removes variables with a secret from the environment of the CLI. The program that starts the review still has them, and a process may ask the kernel for the environment of any other process of the same user. The rules now deny that question (`[SE-02]`).

### Finding 3: A Caller in a Profile Home Protected the Wrong Home

A command that is copied from a brief runs with the home of an agent profile. The rules then closed `.ssh` of the profile and left the real one open. The sandbox now works out the real home itself (`[SE-03]`).

### Finding 4: A Kill Could Leave Secrets Without a Marker

The code deletes the marker first and the copy afterwards. In the prototype the copy is emptied first, and the marker and `.git` go last. A test killed the owner at four points. After three of them, the next review removed the copy. After the fourth, right behind `git worktree add`, the copy holds no secret file yet.

### Finding 5: Idle Helpers Count as Users

A build daemon that Gradle, Xcode or a language server keeps running has files open in the worktree in which it started. Its slot is then "in use" until the daemon ends. This is what the user of that daemon wants, but it surprises after a landing. The report names the program, so the reason is visible (`LCD-2`).

### Finding 6: Stub Reviewers of Existing Tests Write Outside Their Copy

Four existing test files prove that a reviewer was started, or was not, by a file that the stub writes beside the repository. Under the sandbox this file can never appear. "It was not started" would then hold for the wrong reason. Task 09 moves these files into the cache folder of the stub's own CLI, where the rules let it write (`[SE-11]`).

### Finding 7: What the Whole Test Run Showed

`scripts/verify.sh` ran in full on the prototype, before the text changes of Task 10. Four suites failed, and the same four fail on the unchanged `main` in the same isolated home: `tests/test_fpg_english_only_and_ownership.py`, `tests/test_check_tasks_server.py`, `tests/test_execution_infra_acceptance.py` and `tests/test_teet_e2e_acceptance.py`. No Verification row of this epic runs them.

The prototype was then split into one commit for each of Tasks 01 to 10. The `REGRESSION` and `TIER-B` rows of each task ran on its own commit, without the suites that this epic adds, and passed.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01)"]
        HOST["host_guard, conftest.py, verify.sh: no test reads the host"]
    end

    subgraph W2["Wave 2 (task_02, task_03)"]
        USE["_worktree_usage.py: who uses a worktree; pool cleanup and worktree-gc ask"]
        SRV["agy_quota.py: stop the listener only"]
    end

    subgraph W3["Wave 3 (task_04, task_05)"]
        COPY["proof_workspace.py: marker first and last; dashboard keeps a used worktree"]
        ST4["archive-done for one epic; land sets foreign ledger rows aside"]
    end

    subgraph W4["Wave 4 (task_06, task_07)"]
        READY["Kiro offers the model, Claude login outlasts the review"]
        BOX["reviewer_sandbox.py and its rules"]
    end

    subgraph W5["Wave 5 (task_08, task_09)"]
        DISP["Dispatchers and printed commands"]
        REV["run_external_review.py: strip, sandbox, record"]
    end

    subgraph W6["Wave 6 (task_10)"]
        TEXTS["Skill texts and reviewer instructions"]
    end

    subgraph W7["Wave 7 (task_11)"]
        ACC["verify.sh section 67, CHANGELOG, end-to-end acceptance"]
    end

    HOST --> USE
    HOST --> SRV
    USE --> COPY
    USE --> ST4
    COPY --> REV
    READY --> REV
    BOX --> DISP
    BOX --> REV
    DISP --> TEXTS
    REV --> TEXTS
    ST4 --> TEXTS
    TEXTS --> ACC
```

One review after this change:

```mermaid
sequenceDiagram
    participant R as run_external_review
    participant W as proof_workspace
    participant C as checks of the epic
    participant S as reviewer_sandbox
    participant K as Kiro or Claude
    R->>W: review_worktree
    W->>W: remove copies of dead reviews
    W->>W: git worktree add, marker, then caches and secret files
    R->>C: Integration results commands in the copy
    C-->>R: output
    R->>S: remove_secrets(copy)
    S-->>R: number of removed files, or an error that stops the review
    R->>S: can the sandbox start here?
    alt it cannot
        S-->>R: sandbox unavailable, so the next provider is tried
    else it can
        R->>S: sandboxed(command, environment, copy)
        S->>K: start under sandbox-exec with a private temporary folder
        K-->>R: verdict
        R->>R: record with the lines Sandbox and Secrets
    end
    R->>W: end of the review
    W->>W: empty the copy, then remove marker and worktree
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Sandbox | `scripts/reviewer_sandbox.py`, rules in `scripts/reviewer_sandbox.sb` | `sandboxed`, `unavailable_reason`, `clean_environment`, `remove_secrets`, `printed_command`; later rules win; `SECRET_NAMES` and the names in the rules file must stay the same list |
| Review runner | `skills/dev-implementation/resources/scripts/run_external_review.py` | `_start_problem`, `_secrets_note`, `_execute_candidate`; record lines `Sandbox` and `Secrets` |
| Dispatchers | `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `read_only_box`, `_dispatch_direct_non_pool`, `ModelDispatcher._dispatch_direct` |
| Printed commands | `scripts/dev_config.py`, `scripts/resume_context.py` | `cmd_resolve`, `emit_handoff_prompt` through `printed_command` |
| Use of a worktree | `scripts/_worktree_usage.py` | `take_snapshot`, `in_use`, `recent_activity`; callers: `manage_worker_pool.py`, `worktree_gc.py`, `integrate_branch.py`, `tasks_server.py` |
| Review copy | `skills/dev-implementation/resources/scripts/proof_workspace.py` | `review_worktree`, `renew_review_worktree`, `prune_dead_review_worktrees`; `write_review_marker`, `is_dead_review_copy` and `remove_review_copy` in `_worktree_usage.py` |
| Quota server | `scripts/agy_quota.py` | `_server_listeners`, `get_server_pid`, `_still_serves`, `stop_server` |
| Provider ready | `scripts/agy_quota.py`, `scripts/dev_config.py`, `run_external_review.py` | `fetch_kiro_models`, `claude_login_outlasts`, `offeredModels` in the quota data |
| Archive of one epic | `skills/dev-implementation/resources/scripts/sync_task_status.py` | `_epics_to_archive`, `archive-done --epic-dir` and `--all` |
| Ledger rows at a landing | `skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py` | `plan`, `set_aside`, `put_back`, `left_over`; `land` and `restore-ledgers` in `integrate_branch.py` |
| Tests and the host | `tests/host_guard/security`, `tests/conftest.py`, `scripts/verify.sh` | `_host_keychain_guard`, `run_suite`, `D3NEXUS_AGY_POOL_HOME`, `D3NEXUS_HOST_GUARD_LOG` |
| CI registry | `scripts/verify.sh` | Section `"67"` entries in `SUITES` |

Troubleshooting: `sandbox unavailable: ...` names the cause; the most common one is a caller that already runs in a sandbox. When a CLI fails after an update with `Operation not permitted`, run it through `reviewer_sandbox.py --` by hand and compare the refused path with the rules file. `model not offered: <id>` means that the Kiro plan lacks the bound model. `login ends during the review and could not be renewed` means that Claude needs a new login. `IN_USE_PROTECTED` and `preserved_in_use` name the process that holds the worktree; `cannot check: <cause>` means that `lsof` or `ps` gave no usable answer. `HEAD moved <n> min ago` is the quiet period; `--quiet-hours 0` turns it off for one run. `ledger rows of an earlier landing wait in <folder>` is solved with `integrate_branch.py restore-ledgers`. `host guard: a test called 'security ...'` means that a test needs a stand-in of its own.

## Module Contracts and Interfaces

The full contracts are in the tasks. This is the surface that more than one task uses:

1. **`_worktree_usage.in_use(worktree, snapshot=None) -> str | None`** and **`take_snapshot() -> Snapshot`** (`task_02`): the reason why a worktree must stay is `in use by <pid> (<program>)` or `cannot check: <cause>`; `None` means free. **Every removal follows one order**: take the lock where there is one, make all other checks, ask `in_use` without a snapshot, and start the removal with nothing in between. The four places are `apply_removals` and the cache removal (`task_02`), the pool cleanup (`task_02`), the landing (`task_05`) and the dashboard (`task_04`).
2. **`_worktree_usage.recent_activity(worktree, quiet_hours, *, now=None) -> str | None`** (`task_02`): `HEAD moved <n> min ago`; only `worktree-gc` uses it.
3. **`_worktree_usage.write_review_marker(copy)`**, **`is_dead_review_copy(folder) -> bool`** and **`remove_review_copy(folder, git) -> bool`** (`task_04`): the one definition of a dead review copy, used by the review start and by `worktree-gc`.
4. **`_worker_records.checkout_guard(cwd, *, real_home)`** (exists): the write lock of a checkout. Pool cleanup (`task_02`) and landing (`task_05`) hold it from the first check until folder and branch are gone.
5. **`reviewer_sandbox.sandboxed(argv, env, *, copy=None)`** (`task_07`): a context manager that yields the command and the environment to start. It raises `SandboxUnavailable` when the sandbox or the program is missing, and `ValueError` for a CLI that does not belong there. Used by `task_08` and `task_09`.
6. **`reviewer_sandbox.unavailable_reason() -> str | None`**, **`record(cli, env) -> str`**, **`remove_secrets(copy) -> int`**, **`is_secret_name(name) -> bool`** and **`printed_command(argv, mode) -> list[str]`** (`task_07`).
7. **`run_external_review._start_problem(provider, timeout) -> str | None`** (`task_06`, extended by `task_09`): why a provider with enough quota must not start.
8. **`offeredModels`** in the quota data of Kiro (`task_06`): a list of model ids, or `None` when Kiro did not say. `None` never refuses.
9. **`agy_dispatch.read_only_box(mode, argv, env, launcher=None)`** and **`agy_dispatch.SandboxUnavailable`** (`task_08`): used by both dispatchers, so one rule decides which runs are sandboxed.
10. **`tests/rvi_support.py`** (`task_01`; `task_07` and `task_09` add to it): the helpers of all new suites.
11. **Messages that a caller may match**: `sandbox unavailable: <cause>`, `CLI binary '<name>' not found on PATH`, `model not offered: <id>`, `login ends during the review and could not be renewed`, `in use by <pid> (<program>)`, `cannot check: <cause>`, `HEAD moved <n> min ago`, `another write-mode dispatch holds this checkout`, `run restore-ledgers`, and the record lines `- **Sandbox**:` and `- **Secrets**:`.

## Least-Confident Decisions

### LCD-1: The Sandbox Rules Fit Claude and Kiro Now and After an Update

- **Assumption**: The rules let both CLIs log in, refresh the login, keep their sessions and run the commands of a review, and every way out that matters is on the deny list. Kiro reviewed this design under them on 2026-12-25; its login does not need `~/.aws/sso/cache`, so that folder stays closed. Claude ran short prompts with shell commands, and no full review. After `[SE-19]` both ran again with their state folders closed.
- **If wrong**: A missing permission shows as a CLI that ends with an error; the runner then tries the next provider, so no epic gets a wrong verdict. A missing denial shows nowhere, because a list of closed places never proves that a secret is unreachable. `RVI-AR-06` holds the ways out that are known today. Known and accepted: a reviewer can open the other terminals of the user, because a rule against it also breaks the terminal of its own commands; Kiro can change its own login data, which can log later sessions out but runs no code; the temporary folder of the caller is readable, and an agent profile shares it between its sessions; files that `mktemp` makes there can be written, because `mktemp` without a template knows no other place, so a program outside that runs text from such a file could run changed text; Claude can read the login keychain through `/usr/bin/security`; a renamed copy of a refused program is not recognised; a link from a listed secret place to another folder is not followed by the rules; and a program that a reviewer leaves behind in a process group of its own keeps the rights of its sandbox, so it can still write to the path of the copy. The manual checks `M-2` and `M-3` run one real review by each CLI before Gate 5.
- **Tasks**: `task_07_sandbox.md`, `task_08_dispatchers.md`, `task_09_review_runner.md`

### LCD-2: The System Knows Who Uses a Worktree

- **Assumption**: `lsof` and `ps` show every user of a worktree that matters, a job that they miss has moved HEAD within the last 6 hours, and no program starts in the worktree between the last question and the removal. That gap is as long as the answer and the removal take. The write lock closes it for dispatches of the kit in the pool cleanup and the landing, but nothing closes it for a terminal or an editor.
- **If wrong**: A worktree is removed under a job of another user, under one that knows the folder only through an environment variable, or under a program that has just started. Only clean and merged worktrees are removed, so no commit is lost, but the job fails. In the other direction an idle build daemon keeps a slot; the report names it, and the disk space comes back when the daemon ends.
- **Tasks**: `task_02_worktree_in_use.md`, `task_04_review_copy.md`, `task_05_stage4_one_epic.md`

### LCD-3: Setting Ledger Rows Aside Never Loses a Row

- **Assumption**: The ledgers only grow, line by line, and each command that writes them takes the two ledger locks. A union merge that is checked row by row therefore gives each row once.
- **If wrong**: A row could be lost or doubled. The check compares the counts of all rows before the file is replaced, and the original bytes stay in the set-aside until it passes. The first sign is the warning `run restore-ledgers` after a landing, or a landing that refuses. `RVI-ST-06`, `RVI-ST-07` and `RVI-FR-08` cover a writer in between, a kill at three points and a damaged file. Known and accepted: a program that writes a ledger without the two locks, such as an editor, can lose what it writes in the short time of the exchange; and a foreign row that equals a row which the landing brings in, such as the head line of a new table, appears once. The two ledgers of the kit have one table each, so no row of theirs repeats.
- **Tasks**: `task_05_stage4_one_epic.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`a731ab5a`). No other epic is in flight. Cards of two follow-up epics lie in `.devtool/features/`: five wait in the backlog and three are done. Card 05 of `dispatch_supervision_pool_and_full_auto_safety_followups` (slot guard) would touch the same pool functions as Task 02.
- **Downstream Callers**:
  - `cleanup_slots_report`: `cleanup_slots` and `main` of `manage_worker_pool.py`; `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_rsdh_orchestration.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`.
  - `classify_worktrees`, `classify_entry`: `main` of `worktree_gc.py`; `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_awso_end_to_end_acceptance.py`, `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
  - `review_worktree`, `prune_dead_review_worktrees`: `run_external_review.py`; `tests/test_erif_worktree_and_bookkeeping_integration.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`.
  - `get_server_pid`, `stop_server` of `agy_quota.py`: only the same file; `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`. The functions of the same name in `tasks_server.py` are others: they ask the server for its own process number.
  - `guard_checkout`, `cleanup_landed_worker_branches`: only `cmd_land`.
  - `archive-done`: `skills/finishing-a-development-branch/SKILL.md`, `skills/dev-implementation/SKILL.md` and the `stage4-integrator` brief; `tests/test_ohk_worktree_and_pool.py` calls it on an epic branch and passes.
  - `classify_dispatch_failure`: `agy_dispatch.py`, `lifecycle_runner.py`, `dev_config.py`.
  - `_execute_candidate`: three calls in `run_external_review.py`; `tests/test_erif_e2e_acceptance_integration.py` calls it with the provider `agy`, which stays outside the sandbox.
- **Pinned outputs found before BDD authoring**:
  - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py` compares the key set of the cleanup report; `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` counts the buckets of `worktree-gc` and compares the marker.
  - `tests/test_phase2b_cli_and_stage4.py` expects a refused landing for foreign ledger rows; the approved design makes that landing succeed.
  - `tests/test_ghc_docs_and_rules.py` reads a line of `verify.sh`, which stays.
  - `tests/test_dtrp_design_risk_consumers_integration.py` and `tests/test_tto_docs_and_slimming.py` hold that `skills/dev-implementation/references/principal-review-prompt.md` is a pointer, so the sandbox sentence goes into the two real instruction files only.
  - `skills/dev-implementation/SKILL.md` has 4412 of 4470 words, `skills/dev-lifecycle/SKILL.md` 2495 of 2495, `rules/CRITICAL_RULES.md` 8192 of 8192 bytes. The last two are not changed.
  - `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered in `scripts/verify.sh`. Task 01 registers its own suite, so that the full run after it can pass, and Task 11 registers the others. Only these two tasks run this file.
  - Section 8 of `scripts/verify.sh` fails when no tracked text file names a supporting file of a skill in full. `_ledger_set_aside.py` is named in this document and in Task 05, which is enough.
  - No test compares the whole content of `scripts/` or `tests/`, so new files there break none.
- **Static baseline on `main`** (the `TIER-B` rows are scoped to it): `ruff check` and `mypy` pass on every file that a task names. `ruff format --check` already fails on `scripts/agy_dispatch.py`, `scripts/agy_quota.py`, `scripts/worktree_gc.py`, `run_external_review.py`, `lifecycle_runner.py`, `test_audit_account_block.py` and `test_refresh_session.py`. They are left out of the format check only, and a task must not reformat them. `worktree_gc.py` is clean after Task 04, so that task checks it.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/reviewer_isolation/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-epic-guards.xml tests/test_rvi_host_guard_integration.py tests/test_rvi_worktree_in_use_integration.py tests/test_rvi_quota_server_integration.py tests/test_rvi_review_copy_integration.py tests/test_rvi_stage4_integration.py -> build/test-results/rvi-epic-guards.xml
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-epic-sandbox.xml tests/test_rvi_provider_ready_integration.py tests/test_rvi_sandbox_integration.py tests/test_rvi_dispatch_integration.py tests/test_rvi_review_run_integration.py tests/test_rvi_texts_integration.py tests/test_rvi_end_to_end_integration.py -> build/test-results/rvi-epic-sandbox.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| Tests and the host: pool, profiles, keychain (Unit 7) | Task 01 | `tests/test_rvi_host_guard_integration.py` |
| `lsof` and `ps`, pool cleanup, `worktree-gc` (Unit 3) | Task 02 | `tests/test_rvi_worktree_in_use_integration.py` |
| Quota server: listeners and signals (Unit 4) | Task 03 | `tests/test_rvi_quota_server_integration.py` |
| Life of a review copy, dashboard cleanup (Unit 3) | Task 04 | `tests/test_rvi_review_copy_integration.py` |
| `archive-done`, `rebase`, `land`, `restore-ledgers` (Unit 5) | Task 05 | `tests/test_rvi_stage4_integration.py` |
| Models of Kiro, login of Claude, catalogue (Unit 6 and part of Unit 1) | Task 06 | `tests/test_rvi_provider_ready_integration.py` |
| `sandbox-exec` with the real rules, removal of secret files (Units 1 and 2) | Task 07 | `tests/test_rvi_sandbox_integration.py` |
| Direct dispatcher, lifecycle runner, printed commands (Unit 1) | Task 08 | `tests/test_rvi_dispatch_integration.py` |
| Review runner from checks to record (Units 1 and 2) | Task 09 | `tests/test_rvi_review_run_integration.py` |
| Skill texts and reviewer instructions (all units) | Task 10 | `tests/test_rvi_texts_integration.py` |
| Registration, change log, end-to-end acceptance | Task 11 | `tests/test_rvi_end_to_end_integration.py` |

## Verification Environment

- **Data Isolation**: every test sets `HOME` and `REAL_HOME` to a folder under `tmp_path`. The autouse fixtures of `tests/conftest.py` set `D3NEXUS_LOCK_DIR`, `D3NEXUS_WORKER_DIR` and, from Task 01 on, `D3NEXUS_AGY_POOL_HOME`, and put the guard for the keychain tool first on `PATH`. Each repository of a test is a new git repository under `tmp_path`.
- **Sandbox probes**: they start a small stub script under the real `/usr/bin/sandbox-exec`. The secret places are built in the temporary home and hold invented text. The programs that must be refused are called in a harmless form, by their full path, and only inside the sandbox.
- **Where the probes run**: they need macOS and a caller that is not in a sandbox itself. Elsewhere they are skipped with a visible reason. The repository has no CI on another system, and Gate 4 on this machine must show them as run, not as skipped.
- **Processes**: a test ends every process that it starts by its own process number, also when an assertion fails. No test waits for a fixed time where it can wait for an observable state.
- **Forbidden live stores**: `~/.d3nexus/` of the host, the profile folders under `antigravity_homes/`, every real keychain, port `8765`, and the ledgers of the kit repository.
- **Live-Store Sentinel**: `RVI-FR-01` and `RVI-FR-02` hold that a test or suite that calls the keychain tool fails.
- **Real agents**: no test starts one. The manual checks `M-1` to `M-5` of the spec are done by hand before Gate 5.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites.

## Comprehensive BDD Scenario Coverage

The 65 adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `RVI-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`). The table in [Kanban Tasks Breakdown](#kanban-tasks-breakdown) assigns each of them to exactly one task. Every row of the test checklist in the spec has a scenario, except row 7-7 (`[SE-14]`).

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2570 | resolved | |
| 2569 | resolved | |
| 2518 | partial | Not seen: open files of other users, a job that uses a worktree only through an environment variable after the quiet period, and a program that starts between the last question and the removal. |
| 2573 | resolved | |
| 2557 | resolved | |
| 2550 | resolved | |
| 2568 | resolved | |
| 2543 | resolved | |
| 2540 | resolved | |

## Rollout Strategy and Mitigation

1. **The epic branch starts from `a731ab5a` or later.**
2. **Waves**: seven waves with at most two tasks each. The tasks of one wave share no file. Task 04 needs Task 02 and Task 05 needs Task 02; the edges to Task 03 only pair the tasks. The same holds for the edges from Task 06 and Task 07 to Task 04 and Task 05. Later tasks amend some files of earlier ones: `_worktree_usage.py`, `worktree_gc.py` and one test file (02, then 04), `agy_quota.py` (03, then 06), `dev_config.py` (06, then 08), `run_external_review.py` (06, then 09), `tests/rvi_support.py` (01, 07, 09) and `verify.sh` (01, then 11).
3. **After Task 01, `scripts/verify.sh` runs once in full**, by a Role 2.3 subagent that the Orchestrator dispatches, because Task 01 changes how it runs. No other new suite exists at that time, so the run can pass. Between Task 02 and Task 11 the file is not run in full, because `tests/test_g4t_verify_flags.py` would name the suites that Task 11 registers. Gate 4 runs it again.
4. **The order follows the request of Role 1.0**: fixtures (Task 01), then guards (Tasks 02 to 05), then sandbox and secrets (Tasks 06 to 09).
5. **The epic runs on the code it changes.** The installed kit runs the reviews of this epic, and it has no sandbox. A Kiro review of this epic therefore runs in a hand-made sandbox with the rules of Task 07 and not with the older ones (Finding 1).
6. **Before Gate 5**, the manual checks `M-1` to `M-5` of the spec run from the epic worktree. A row that was not run is reported as "not run".
7. **What users notice**: `archive-done` on a branch that is not an epic branch stops when several epics are finished. `worktree-gc` keeps a worktree for 6 hours after its last commit. A landing no longer refuses because of ledger rows of other epics. A Kiro or Claude review started from inside a sandbox is skipped.
8. **After landing, by Role 2.1**: `d3nexus obs-close-epic reviewer_isolation --base main`; tick Epic D in the open-work checklist.
9. **After the plugin is updated, on this machine only**: bind the Kiro review to `kiro-sol` with effort `high` through `dev-config` (decision D4).
10. **Installed copies**: an older kit judges a marker with the new field by the process number, as before. A record without the lines `Sandbox` and `Secrets` stays valid.
11. **Rollback of the code**: each task lands as its own commit. Reverting Task 07 needs the revert of Tasks 08 and 09 first, and reverting Task 02 that of Tasks 04 and 05. A set-aside that is left in `<git common dir>/d3nexus/ledger-set-aside/` must be restored before Task 05 is reverted.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_host_isolation.md) | 1 | Guard for the keychain tool, a home for the agent pool that tests can set, repaired fixtures, shared test helpers (Unit 7) | RVI-HP-01, RVI-EC-01, RVI-ST-01, RVI-AR-01, RVI-FR-01, RVI-FR-02 | full |
| [Task 02](task_02_worktree_in_use.md) | 2 | `_worktree_usage.py`; pool cleanup and `worktree-gc` keep a worktree in use; quiet period (Unit 3) | RVI-HP-02, RVI-EC-02, RVI-EC-03, RVI-ST-02, RVI-ST-03, RVI-AR-02, RVI-FR-03 | full |
| [Task 03](task_03_quota_server.md) | 2 | Find and stop the quota server by its listening socket and its command line (Unit 4) | RVI-HP-03, RVI-EC-05, RVI-ST-04, RVI-AR-03, RVI-FR-04 | full |
| [Task 04](task_04_review_copy.md) | 3 | Marker with owner and start time, removal in the right order, one rule for all callers; the dashboard keeps a used worktree (Unit 3 and the section on files on disk) | RVI-HP-04, RVI-EC-04, RVI-EC-06, RVI-ST-05, RVI-FR-05 | full |
| [Task 05](task_05_stage4_one_epic.md) | 3 | `archive-done` for one epic; `land` keeps foreign ledger rows; commit format of a base merge; a used slot survives the landing (Units 3 and 5) | RVI-HP-05, RVI-HP-06, RVI-EC-07, RVI-ST-06, RVI-ST-07, RVI-ST-08, RVI-AR-04, RVI-FR-06, RVI-FR-07, RVI-FR-08 | full |
| [Task 06](task_06_provider_ready.md) | 4 | Models that Kiro offers, `kiro-sol` in the catalogue, a Claude login that outlasts the review (Unit 6, part of Unit 1) | RVI-HP-07, RVI-EC-08, RVI-EC-09, RVI-ST-09 | full |
| [Task 07](task_07_sandbox.md) | 4 | `reviewer_sandbox.py` and its rules; removal of secret files (Units 1 and 2) | RVI-HP-08, RVI-EC-10, RVI-EC-11, RVI-EC-13, RVI-ST-10, RVI-AR-05, RVI-AR-06, RVI-AR-07, RVI-AR-08, RVI-AR-12, RVI-AR-13 | full |
| [Task 08](task_08_dispatchers.md) | 5 | Direct dispatcher, lifecycle runner, printed commands, error texts of a missing model or sandbox (Units 1 and 6) | RVI-HP-10, RVI-AR-09, RVI-FR-09, RVI-FR-10, RVI-FR-11, RVI-FR-15 | full |
| [Task 09](task_09_review_runner.md) | 5 | Strip after the checks, sandbox for Kiro and Claude, fresh copy for the next reviewer, record lines, skip reasons (Units 1 and 2) | RVI-HP-09, RVI-EC-12, RVI-ST-11, RVI-AR-10, RVI-FR-12, RVI-FR-13 | full |
| [Task 10](task_10_texts.md) | 6 | Skill texts, the Stage 4 brief and the two reviewer instructions name the new commands and reasons (all units) | RVI-HP-11, RVI-AR-11, RVI-FR-14 | full |
| [Task 11](task_11_registration_and_acceptance.md) | 7 | `verify.sh` section 67, `CHANGELOG.md`, one epic from review to landing | RVI-HP-12, RVI-ST-12 | full |

## Spec Errata

- **[SE-01] More ways out of the sandbox are closed**: Spec section "Unit 1". The list of the spec leaves `open` available, and it starts programs outside the sandbox (Finding 1). The rules also deny `open` through LaunchServices, Apple events, job creation, and the sockets of Docker, tmux and the SSH agent. `SSH_AUTH_SOCK` is removed from the environment.
- **[SE-02] The environment of other processes is hidden**: Spec section "Unit 1". Without this, a removed variable can be read back from the program that starts the review (Finding 2).
- **[SE-03] The sandbox always protects the real home**: Spec section "Unit 1". The spec says "the real home"; the module works it out itself, so it also holds for a command that a person or an agent runs in the home of an agent profile (Finding 3).
- **[SE-04] A printed read-only command for Kiro is sandboxed too**: Spec sections "Unit 1" and "Structural Inventory". `dev_config.py resolve` and the briefs print a command that an agent then runs by hand. For a read-only run of Kiro they print `python3 <kit>/scripts/reviewer_sandbox.py -- kiro-cli chat ...`, so `reviewer_sandbox.py` has a command line.
- **[SE-05] Details of the rules**: Spec section "Unit 1". Beside the marker, `.git` of the copy cannot be written, because it says which repository later git commands use. Shell start files are closed by the start of their name, so that backup copies are closed as well. The temporary folder of the session that starts the review stays readable, and those of other sessions are closed. `sh`, `bash` and `zsh` ignore `TMPDIR` for a here document. The first version of the rules let them write such files in the public temporary folders; `[SE-21]` closes these folders.
- **[SE-06] Two more modules**: Spec section "Structural Inventory". The shared functions about worktrees are in `scripts/_worktree_usage.py`, and those about ledger rows in `_ledger_set_aside.py` beside `integrate_branch.py`.
- **[SE-07] How a review copy is removed**: Spec section "Files on Disk and Their Lifetime". The copy is emptied first; the marker and `.git` go last, also in `worktree-gc`. A folder that a check has write-protected gets its permission back. When the copy cannot be emptied, it keeps its marker, a warning names it, and the next review tries again.
- **[SE-08] Four details of "in use"**: Spec section "Unit 3". `worktree-gc` also leaves the caches of a used worktree alone. The quiet period is judged once, when the worktrees are listed; the question about users is asked again before a removal. A folder `*-review-<number>` whose number belongs to a running process stays protected, even without a marker. An idle build daemon counts as a user (Finding 5).
- **[SE-09] What counts as the quota server**: Spec section "Unit 4". A listener is the server only when its command line names `agy_quota`. The server moves to one of the next nine ports when its port is taken, so a process from the pid file also counts when it listens there.
- **[SE-10] Two rules for a left-over set-aside**: Spec section "Unit 5". `land` looks for one before it does anything else. A set-aside folder without a manifest is from a landing that had not touched a ledger yet; `restore-ledgers` deletes it.
- **[SE-11] The list of existing tests that change**: Spec section "Existing Tests That Change". Not in the list, but changed: `tests/test_fpg_dashboard_sync.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py` and `tests/conftest.py` (`task_01`), `tests/test_check_quota_dynamic_provider_tiers.py` (`task_03`), `tests/test_erif_worktree_and_bookkeeping_integration.py` (`task_04`), and `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_erif_scope_and_revision_integration.py` and `tests/test_erif_runner_isolation_and_preflight_integration.py` (`task_09`, Finding 6). On the list, but unchanged: `tests/test_awso_end_to_end_acceptance.py`, `tests/test_rsdh_orchestration.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `tests/test_gpr_pre_review_receipt_integration.py`, `tests/test_tasks_ui_epic_execution_tabs.py` and `tests/test_ghc_docs_and_rules.py`. The home that tests can set for the agent pool is the new variable `D3NEXUS_AGY_POOL_HOME`.
- **[SE-12] No stored Claude login does not skip Claude**: Spec section "Unit 1". The check asks whether a stored login ends too early. When none is stored, Claude starts and reports the missing login itself, as today.
- **[SE-13] The name rule also removes harmless variables**: Spec section "Unit 1". A name that ends in `PASS` counts, so `COMPASS` is removed as well. No CLI needs such a variable.
- **[SE-14] Checklist row 7-7 has no scenario**: Spec section "Step 1: Test Fixtures". It asks for a full run of `scripts/verify.sh` without an entry in the guard's log. Gate 4 runs that command, and `RVI-FR-02` holds that an entry fails the suite.
- **[SE-15] The `Secrets` line leaves out names that are on the secret list**: Spec section "Unit 2". The caches that the kit copies include `secureFiles`. This folder is removed and therefore not a place that was "not searched".
- **[SE-16] A missing program is named**: Spec section "Error Handling". `sandbox-exec` reports a missing CLI in its own words, and the kit would take that for a failed task. The module looks for the program first and says `CLI binary '<name>' not found on PATH`.
- **[SE-17] The dashboard says that it kept a worktree**: Spec section "Unit 3". The message after cancelling an epic reads "kept <n> worktree(s) in use".
- **[SE-18] A gap before the removal stays**: Spec section "Unit 3: A Worktree in Use Is Not Removed". Its list "What it cannot see" does not name a program that starts in the worktree between the last question and the removal. The question is now fixed as the last command before each removal, and `RVI-ST-02` and `RVI-AR-02` hold that order. The write lock closes the gap for dispatches of the kit in the pool cleanup and the landing. For other programs it stays open (`LCD-2`).
- **[SE-19] The state folder of a CLI is closed for writing**: Spec section "Unit 1". The spec opens the session folders of a CLI and closes a list of settings in them, and it accepts that Claude writes `~/.claude.json`. The review of Task 07 showed that this list was too short: every Claude session sources `~/.claude/shell-snapshots/*.sh`, and all profiles share this folder. Kiro keeps its own program, its memory and its permissions in its state folders. Writing there is now closed, and only the session files that the CLI cannot do without are open; for Claude this is one folder of its own review copy. `~/.claude.json` is closed too. The rules also close `TIOCSTI`, the keys and transcripts of other Claude sessions, the state of the IDEs, and the temporary files of `zsh`. The second review of Task 07 found the same way out for Kiro, whose sessions of all workspaces lie in `~/.kiro`. Kiro now gets an empty state folder for each run through `KIRO_HOME`, and `~/.kiro` is closed for reading and writing. Both CLIs were tested under these rules on 2026-12-26.
- **[SE-20] The next reviewer gets a fresh copy**: Spec section "Unit 2". The spec lets all candidates of one review share one copy. A sandboxed reviewer may write to it, and what it leaves in a cache or in an ignored file shows no change. The next reviewer can be Antigravity or Codex without this sandbox and would run it. After a sandboxed reviewer without a verdict the copy is therefore replaced, with new caches and a new strip. When the old copy cannot be removed, the review stops.
- **[SE-21] Here documents stay in the places of the reviewer**: Changes the scenario `RVI-EC-13`; Role 1.0 approved this on 2026-12-26. `sh` and `bash` keep a here document in `/private/var/tmp` together with those of all other programs. A reviewer that may make and delete such files can replace the document of a program outside the sandbox before that program runs it; a trial did it in 1 of 40 runs with a large document. No rule can tell the files apart, so the folder is closed. Here documents of all three shells work in the review copy. In a read-only run of Kiro without a copy they work in `zsh`, which Kiro uses, and `sh` and `bash` report an error.
- **[SE-22] The state of the runner is not a new file**: Scenario `RVI-HP-12` in `bdd_scenarios.md`. It says that the main checkout has no new file. The review runner itself, outside the sandbox, writes its heartbeat and events to `.devtool/state/` and `.devtool/logs/`, which git ignores. The test therefore compares all other files and checks the refused write of the reviewer by itself.
- **[SE-23] The pool cleanup ends orphan workers**: Spec section "Unit 3". To take the write lock of a slot, the cleanup uses the guard of the dispatcher. This guard first ends a recorded worker whose supervisor is dead, also in a slot that the cleanup then keeps. That is the rule of the dispatcher since `dispatch_truthfulness`; a worker with a living supervisor is never ended.
- **[SE-24] A named cache of a dirty slot can go in the quiet period**: Spec section "Unit 3" and the reasons of Task 02 say that the caches of a slot in its quiet period stay. This holds for a slot without changes. For a slot with untracked files only, `--prune-cache-dir <name>` removes the named cache as before, because a test on `main` asks for it: the user names the cache, a cache can be built again, and the question about users still comes first.
- **[SE-25] A run of the lifecycle runner without a mode is a write run**: Spec section "Unit 1". The runner always says whether a run is read-only. A call of its inner function without that information, which only a test on `main` makes, is started as before and without the sandbox.
- **[SE-26] A landing that fails joins the ledger rows back**: Spec section "Unit 5". Its failure table says that the original bytes are written back when the merge or the check after it fails. The ledger locks are free during the merge, so another command of the kit can add a row in that time, and writing the old bytes back would lose it. The landing therefore joins the set-aside rows into the ledger as after a success. Without a writer in between, the file has its original bytes again. A real review of the spec by Claude (manual check `M-3`) named this difference.
- **[SE-27] Connections to this machine are closed**: Spec sections "Unit 1", "Non-Goals" and "Shipped Announcement" say that the network stays open. A server on this machine can start programs for whoever asks, so it is a way out like the sockets of `[SE-01]`; a real review by Claude (manual check `M-3`) showed it. The rules now refuse every connection to 127.0.0.1, ::1 and the own address in the local network, for both CLIs. The internet stays open, because the model is remote. The price: a test that a reviewer runs against its own local server fails with `Operation not permitted`; the checks before the review run it outside the sandbox. Role 1.0 approved this on 2026-12-26.
- **[SE-28] A login that cannot be read counts as stored**: Adds to `[SE-12]`. Claude starts without a login only when it is certain that none is stored: the keychain item or the file does not exist, or it holds no token. When the keychain gives no clear answer, the login may be there and too short, so Claude is skipped. The two rounds of the cross-model review named this case.

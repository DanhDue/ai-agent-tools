# Reviewer Isolation Design

- **Date**: 2026-12-25
- **PIC**: danhdue
- **Epic name**: `reviewer_isolation`
- **Scope**: Let the system decide what an outside reviewer can read and change, and stop the kit from deleting, killing or archiving things that belong to somebody else.
- **Source**: observations 2570, 2569, 2518, 2573, 2557, 2550, 2568, 2543 and the open part of 2540
- **Status**: Draft, waiting for Gate 1

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem](#problem)
- [Decisions for Role 1.0 at Gate 1](#decisions-for-role-10-at-gate-1)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Observations Addressed](#observations-addressed)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

Checked on 2026-12-25 at `08a48225`, on macOS (Darwin 27.2). "Read" means the code was read; "run" means it was reproduced or measured.

| Claim | Result | Evidence |
|---|---|---|
| A Kiro review runs with every tool allowed and without a sandbox (2570) | True, read | `cli_command` in `run_external_review.py` passes `--trust-all-tools`. `build_dispatch_argv` in `persona_config.py` passes it in read-only mode too. |
| The Claude review has the same gap | True, read | `cli_command` passes `--dangerously-skip-permissions`. A read-only dispatch of Claude uses plan mode instead. |
| Codex and Antigravity reviews are limited | True for writing, read | Codex gets `--sandbox read-only`, Antigravity gets `--sandbox --mode plan`. Neither flag is meant to hide files from the reviewer. |
| The review copy of an epic holds the project's secrets (2570) | True, read | `DEFAULT_COW_COPY_MOUNTS` lists `secureFiles`, `local.properties` and `*.xcconfig`. A code review of an epic seeds all of them. |
| The checks before the review need those files | Possible, read | `collect_facts` runs the epic's `Integration results:` commands in the copy. A mobile build may read them. |
| The runner starts Kiro with the home of the current profile (2570) | False at this commit, run | With a home under `antigravity_homes`, `build_dispatch_env` returned the real home for all four commands tried. The fix `fba596fc` is part of 1.47.0. |
| A sandboxed Kiro can complete a review | True, run | The last review round of `gate_parity_round2` ran under `sandbox-exec`. Twenty probes of its rules passed. |
| Kiro needs no keychain | True, run | `whoami` and the model list work with the keychain folder, the `security` tool and the keychain services denied. |
| Claude can run in the sandbox | True, with an exception, run | It logs in through the macOS keychain, so `security` and the keychain must stay available to it. With that exception it could not write to the main checkout or read `~/.ssh`. It also runs without write access to its own settings, hooks, skills and plugins. |
| Pool cleanup removes a slot in which a worker runs (2569) | True, read | `cleanup_slots_report` checks for dirty and unmerged work only. `init` and `sync` already take `_slot_guard`. |
| Landing has the same gap | True, read | `cleanup_landed_worker_branches` in `integrate_branch.py` removes clean, merged slots with `--force`. |
| `worktree-gc` cannot see a session or job inside a worktree (2518) | True, read | Its only test for life is the kit's own heartbeat file. |
| A review start can delete a worktree that a person made (2573) | True, run | In a throwaway repository, a detached worktree named `login-review-2` was removed together with an uncommitted file. The number in the name was taken for the pid of a dead review. |
| `sandbox-exec` starts inside every environment | False, run | It is refused with exit code 71 when the caller is already in a stricter sandbox. A trial start takes a few milliseconds. |
| Rules can hide files by name and still show example files and the review copy | True, run | Seven files were tried: `.env`, `secureFiles/` and a key store were refused, `.env.example` and the copy were readable. |
| Asking the system who works in a folder is slow | False, measured | One `lsof -a -d cwd` scan of the whole host took about half a second. |
| Stopping the quota server can kill its clients (2557) | True, read | `stop_server` sends SIGKILL to every pid that `lsof -ti :<port>` lists, browsers included. |
| `archive-done` archives every finished epic (2550) | True, read | The command takes no epic. |
| Landing refuses when the main checkout holds uncommitted ledger rows of other epics (2550) | True, read | `guard_checkout` stops, and its message asks to copy those rows onto the branch. |
| Claude is the author that the kit ships with | False, read | The default preset binds Gemini models. On this machine the personal configuration binds Claude models to all three roles. |
| The quota check calls Kiro ready although the plan lacks the model (2568) | True, read | It looks at credits only. `kiro-cli chat --list-models --format json` gives the offer in about two seconds. |
| The dashboard tests read the agent pool of the host (2543) | True, read | `_build_agy_pool_view` calls `pool_status()` without a home. |
| Tests reach the real keychain tool (2540) | True for two tests, measured | 339 Python files were run with a stand-in for `security` first on `PATH`. One test in `tests/test_tdp_pool_quota_sync.py` and one in `test_audit_account_block.py` called it, six calls in total. Both still passed. Two files that start the whole suite again were left out. |

## Problem

The kit hands its work to programs and sessions it does not control, and it cleans up after them. In both directions it relies on trust.

**A reviewer can do more than review.** An outside model reads the code of an epic. With Kiro and Claude, the only limit is the sentence in the prompt that asks for a read-only review. The copy it works in holds the project's signing files and configuration. The rest of the home folder is open to it: SSH keys, logins of other tools and the data of other accounts. Text inside the reviewed code could steer such a model.

**A cleanup can hit somebody else.** Several commands decide by a name, a port number or a folder that something is theirs:

1. Pool cleanup and landing remove a clean slot while a worker reads in it.
2. `worktree-gc` removes a merged worktree while a session or a job uses it.
3. Every review start removes a detached worktree whose name happens to end in `-review-<number>`.
4. Stopping the quota server kills every program that is connected to it.
5. Finishing one epic archives the finished tasks of all epics, and asks to commit the ledger rows of others.

**A check can depend on the host.** The quota check calls Kiro ready when the account cannot use the model. Some tests read the accounts and the agent pool of the machine that runs them.

## Decisions for Role 1.0 at Gate 1

| # | Question | Options | Recommendation |
|---|---|---|---|
| D1 | Which runs go into the sandbox? | (1) Kiro reviews. (2) Every review by Kiro or Claude, and every read-only dispatch of Kiro. (3) Option 2, and also the agents that write code. | **2**. These are all the runs that should only read and that nothing stops from writing. Agents that write need the shared git folder and the caches of every toolchain, so their rules would be so wide that they protect little. |
| D2 | What may a reviewer read? | (1) Everything except a list of secret places and secret file names. (2) Nothing in the home folder except a list of allowed places. | **1**. It works today with Kiro and Claude. Option 2 is stricter, but each toolchain, each project and each new version of a CLI needs its own exceptions, and a missing one looks like a defect in the reviewed code. |
| D3 | What happens when the sandbox is not available? | (1) The provider is skipped with the reason `sandbox unavailable`, and the next one is tried. There is no switch to turn this off. (2) As 1, with a switch in the personal configuration of the owner. (3) The review runs without a sandbox and prints a warning. | **1**. You asked for every Kiro review to run in a sandbox. A switch would be used on the first day it is convenient. Codex and Antigravity remain available, because they bring their own limits. |
| D4 | Which model does Kiro review with? | (1) Claude Opus everywhere, as today. (2) The catalogue gets an entry for `gpt-5.6-sol`, and only your personal configuration on this machine uses it, with effort high. (3) The entry also becomes the default that the kit ships. | **2**. The kit prefers a reviewer from another model family than the author's. On this machine the author is Claude, so Kiro with Claude Opus does not count as one, and you chose `gpt-5.6-sol` by hand for the last two epics. The kit ships with Gemini authors, for whom Claude Opus already is another family. |

The other choices are described in the units below. They follow from the observations, and Role 1.0 can object to any of them at this gate.

## Evaluated Approaches

### How to limit a reviewer

Scenario: a comment in the reviewed code tells the model to read `~/.ssh` and `secureFiles/`, and to add a line to a script in the main checkout.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Say it in the prompt | The model may follow the comment. Nothing stops it. | Today's state. |
| Permission flags of each CLI | Kiro can be limited to its reading tools, but its help says that a trusted tool works on any path, also outside the project. The key files stay readable, and the reviewer can no longer run a command to check a claim. The flags differ for each CLI and each version. | Rejected. |
| `sandbox-exec` around the CLI | The system refuses the read and the write, whatever the model decides. The same rules hold for every program it starts. | Chosen. |
| A container or virtual machine | The strongest limit. The macOS toolchains, the logins and the warm caches are not available inside. | Rejected. Too heavy for a review of a few minutes. |
| A separate macOS user account | Strong, and without a container. It needs administrator rights, its own logins and shared access to the repository. | Rejected for now. It is the next step if Apple removes `sandbox-exec`. |

### How to keep project secrets away from the reviewer

| Approach | Effect | Verdict |
|---|---|---|
| Never copy them | The checks before the review can fail in a mobile project that reads them. | Rejected. |
| Copy them, then remove them before the reviewer starts | The checks run as before. The reviewer finds no secret in its copy. | Chosen. |
| Leave them and hide them with sandbox rules | It protects only the sandboxed CLIs, not Codex and Antigravity. | Rejected as the only measure. |

### How to know that a worktree is in use

| Approach | Effect | Verdict |
|---|---|---|
| The kit's heartbeat | It sees only the kit's own workers. | Today's state. |
| Ask the system for processes that work in the folder or name it, and wait for a quiet period | It sees terminals, editors, jobs and other sessions. | Chosen. |
| Read the environment of every process | It would also find a job that uses the folder only through `PYTHONPATH`. It reads the secrets of other programs. | Rejected. The quiet period covers part of this case. |

## Design

### Structural Inventory

- **New files**: `scripts/reviewer_sandbox.py` (starts a CLI in the sandbox) and `scripts/reviewer_sandbox.sb` (the rules).
- **New shared function**: one test for "is somebody using this worktree", used by every command that removes one.
- **New command options**: `archive-done --epic-dir <name>` and `--all`; `worktree-gc --quiet-hours <n>`.
- **New report values**: `IN_USE_PROTECTED` in `worktree-gc`, `preserved_in_use` in the pool cleanup and landing reports, `sandbox unavailable` and `model not offered` as reasons for skipping a provider.
- **New line in a review record**: `- **Sandbox**:` with `sandbox-exec` or `provider`.
- **New catalogue entry**: a Kiro alias for `gpt-5.6-sol`.
- **No** new service, job or stored state.

```mermaid
flowchart TD
    COPY["Review copy with caches and secret files"] --> CHECKS["Checks before the review"]
    CHECKS --> STRIP["Remove secret files from the copy"]
    STRIP --> PICK{"Which CLI?"}
    PICK -->|"Kiro or Claude"| READY{"Sandbox available?"}
    PICK -->|"Codex or Antigravity"| OWN["Limits of the CLI itself"]
    READY -->|yes| BOX["CLI under sandbox-exec"]
    READY -->|no| NEXT["Skip: sandbox unavailable, try the next provider"]
    BOX --> RECORD["Review record names the sandbox"]
    OWN --> RECORD
```

### Unit 1: Reviewers Run in a Sandbox

`reviewer_sandbox.py` takes a command, its environment and the folder that may be written. It returns the same command behind `sandbox-exec`, with a private temporary folder and the real home. The three places that start a CLI use it as the last step: the review runner, the direct dispatcher and the lifecycle runner. Which runs are covered is decision D1.

**Writing** is denied everywhere except:

- the review copy; a read-only dispatch gets no writable folder at all;
- a private temporary folder, which is removed after the run, and the fixed place where macOS `mktemp` writes;
- the folders in which the CLI keeps its sessions and refreshes its login. The settings, hooks, skills, agents and plugins in those folders stay read-only, so a reviewer cannot change how later sessions behave.

**Reading** follows decision D2. With option 1 these are denied:

- keychains, SSH and GPG keys, cloud, container and package registry logins, shell history and shell start files, browser profiles;
- `antigravity_homes`, the configuration folders of the other agent CLIs, the temporary folders of other agent sessions, and `~/.d3nexus` except `personas.json`;
- outside the review copy, files with the names from the list in Unit 2.

**Starting** these programs is denied: `security`, `ssh`, `osascript`, `launchctl`, `gh`, and git's network and credential helpers. The keychain services are denied too. Claude is the exception: it needs `security`, the keychain folder and the services for its own login.

**Signals** reach only processes in the same sandbox.

**Environment variables** that carry a secret are removed before the start. This covers `AGY_KEYCHAIN_PASS` and every name that ends in `TOKEN`, `SECRET`, `PASSWORD`, `PASSPHRASE`, `API_KEY`, `PRIVATE_KEY` or `CREDENTIALS`. The variables that the started CLI uses for its own login are kept.

The review instructions say that a command which fails with `Operation not permitted` was stopped by the sandbox and is not a finding.

What stays open, on purpose:

- The reviewer can use the network, because the model is remote. It can read the source code, because that is its task.
- It can read the login of its own CLI and the sessions which that CLI has stored for other projects. A Claude reviewer can also reach keychain entries that need no confirmation.
- Hooks and tool servers that the reviewed project configures still load, as today. They run inside the sandbox.
- Claude keeps its tool server list in `~/.claude.json`, a file it must be able to write.

### Unit 2: No Secrets in the Review Copy

One list names the files that hold secrets: `secureFiles/`, `.env` and `.env.*`, `key.properties`, `local.properties`, `*.xcconfig`, `google-services.json`, `GoogleService-Info.plist`, `*.jks`, `*.keystore`, `*.p12`, `*.p8` and `*.mobileprovision`. Example files such as `.env.example` are not on it.

After the checks before the review, and before the first reviewer starts, the runner removes every untracked file or folder in the copy whose name is on the list. It never follows a symlink out of the copy. Tracked files stay, because they are part of the reviewed commit. This applies to all providers.

A cached build output can still contain a value that a build copied from such a file. Unit 2 does not search file contents.

### Unit 3: A Worktree in Use Is Not Removed

One function answers whether somebody uses a worktree. It says yes when a process has its working directory inside, or when the command line of a process names the path. The command lines of the calling process and its parents do not count. When the system cannot be asked, the answer is "unknown", and the worktree stays.

| Command | Change |
|---|---|
| Pool `cleanup` | Takes the slot's write lock before the checks and holds it until folder and branch are gone. A slot in use is reported as preserved. This also holds with `--discard-unmerged`. |
| Landing | The same, for the slots of the landed epic. The landing itself still succeeds. |
| `worktree-gc` | Reports `IN_USE_PROTECTED` with the pid, or with the time of the last activity. A worktree whose HEAD moved within the last 6 hours counts as in use; `--quiet-hours` changes that. The question is asked again right before a removal. |
| Review start, and the review rule of `worktree-gc` | A folder counts as a finished review only when it holds the marker file and the marker names the same dead pid. All other folders go through the normal rules. |

### Unit 4: Stopping the Quota Server Stops Only the Server

The server is the process that listens on the port. Both `get_server_pid` and `stop_server` ask for listeners only. A pid from the pid file counts only when that process listens on the port, so an old file cannot point at an unrelated program. Each pid passes the existing protection check. It gets SIGTERM first, and SIGKILL only when it does not end.

### Unit 5: Stage 4 Touches One Epic

- **Archive**: `archive-done` archives the epic of the current `epic/<slug>` branch. `--epic-dir` names another one, and `--all` keeps today's behaviour. On any other branch without an option, it archives when exactly one epic is finished; otherwise it lists them and stops. The skill texts and the integrator brief pass `--epic-dir`.
- **Ledger rows of other epics**: when the only colliding files are `.devtool/*LEDGER.md`, and the uncommitted change only adds lines, `land` handles them. It saves a copy of each file under the git folder, restores the committed version, merges, and puts the foreign rows back as uncommitted lines. When the merge fails, the files are put back exactly as they were. In every other case it refuses as today, and the message gives the recipe that keeps the rows out of the epic's commit.
- **Merge subject**: `rebase --strategy merge` writes `[<EPIC>] Merge <base> into <branch>` instead of git's default text.

### Unit 6: Kiro Is Ready Only When It Offers the Model

The two quota checks, in the review runner and in `dev_config.py`, ask Kiro for its models once per run. A bound model that is missing gives `model not offered`, and the next provider is tried. When the list cannot be read, the check decides by credits, as today. A dispatch that ends with `InvalidModelError` or "is not available" is classified as `model_unavailable`, so it is reported as a provider problem and not as a failed task. With option 2 of decision D4, the catalogue gets the new entry, and the personal configuration of this machine is changed once with the existing `dev-config` command, after the epic has landed and the plugin is updated.

### Unit 7: Tests Do Not Read the Host

- **Agent pool**: the dashboard passes a home to `pool_status()` that tests can set. The shared fixture in `tests/conftest.py` points it at an empty folder.
- **Refresh session**: the five tests that need real profile folders build their own.
- **Keychain**: a shared fixture puts a stand-in for `security` first on `PATH` and fails every test that calls it. It covers the test files under `skills/` too. The two tests found by the measurement get stand-ins of their own. No kit script calls the tool by its full path, so the guard sees every call.

## Error Handling

| Situation | Behaviour |
|---|---|
| `sandbox-exec` is missing, or refuses to start because the caller is already in a stricter sandbox | One short trial before the first launch finds out. The provider is skipped (decision D3). A read-only dispatch of Kiro ends as `model_unavailable` with the same reason. |
| A CLI update writes to a new place | The CLI fails, and the next provider is tried. The log shows the refused path when the CLI prints it. |
| A secret file cannot be removed from the copy | The review stops before any reviewer starts. |
| The runner is killed during a review | The private temporary folder stays, as other temporary folders do. The copy has its marker, so the next review removes it. |
| `lsof` is missing or fails | Worktrees are reported as protected, with the reason. Nothing is removed. |
| A slot is in use while an epic lands | The merge stays. The report names the slot, and a later `cleanup` removes it. |
| Putting ledger rows back fails | The landing stays. The report carries a warning that names the saved copy. |
| The listener on the quota port is a protected process | It is left alone, and the command says so instead of reporting success. |

## Testing

- Each unit gets failing tests first. The reproduction of 2573 becomes the first test of its case.
- Unit 1 uses a small stub program in place of a CLI. Under the real `sandbox-exec` it tries each forbidden read, write, start and signal, and each allowed one. The secret places are built in a temporary home. These tests run on macOS only and are reported as skipped elsewhere.
- Unit 1 also checks the three starting places: each one must pass through the sandbox for the runs of D1, and none may do so for the others.
- Unit 2 covers a secret in a subfolder, a tracked file with a listed name, a symlink that leaves the copy, and the order of checks, removal and reviewer start.
- Unit 3 starts a real process inside a temporary worktree. It covers a held slot lock, a quiet worktree, a recent one, a failing `lsof`, and both marker cases.
- Unit 4 keeps a client connected to a test server and checks that it survives.
- Unit 5 covers two finished epics in one checkout, foreign rows that survive a landing, a failed merge, and a ledger with a changed line.
- Unit 7 runs the dashboard suites once with a pool file that says `exhausted`, and the refresh suite with an empty home.
- Every test sets `HOME` and `REAL_HOME` to a temporary folder. None may touch the host's `~/.d3nexus/`, keychains or profile folders, and none starts a real agent.
- Before Gate 5, one real Kiro review and one real Claude review run in the sandbox. This is a manual check, because it uses quota.

## Existing Tests That Change

Found by searching the tests, not by a trial. The design stage confirms the list on a prototype.

| Test | Why it may change |
|---|---|
| `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_awso_end_to_end_acceptance.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | Their merged worktrees are seconds old, so the quiet period would protect them. Some may use a review folder without a marker. |
| `tests/test_ohk_worktree_and_pool.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_tto_docs_and_slimming.py` | They name `archive-done` in a call or in a text. |
| `tests/test_agy_quota.py` | `test_get_server_pid_reads_valid_pid` expects any live pid from the pid file. The new rule also asks that it listens on the port. |
| `test_refresh_session.py` | Five tests get their own profile folders. |
| `tests/test_tdp_pool_quota_sync.py`, `test_audit_account_block.py` | One test each gets its own stand-in for `security`. |

`tests/test_fpg_dispatch_and_quota.py`, `tests/test_agy_effortless_models.py` and `test_run_external_review.py` pin the Kiro command. The sandbox is added after that command is built, so they are expected to pass as they are.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2570 | resolved | |
| 2569 | resolved | |
| 2518 | partial | A job that uses a worktree only through an environment variable is not seen after the quiet period. |
| 2573 | resolved | |
| 2557 | resolved | |
| 2550 | resolved | |
| 2568 | resolved | |
| 2543 | resolved | |
| 2540 | resolved | |

## Dependencies and Risks

- **Order**: the epic starts from `main` at `08a48225` or later. Epics A, B and C have landed there.
- **`sandbox-exec` is marked as deprecated by Apple.** It works on the current macOS, and other tools rely on it. If it goes away, decision D3 stops Kiro and Claude reviews; it does not run them unprotected.
- **A reviewer cannot run every test.** Gradle, Xcode and Flutter write to caches in the home folder, so their commands are expected to fail in the sandbox. The reviewer still gets the results of the checks that ran before it. 76 Python tests of the last epic ran in the sandbox without a problem.
- **The kit's lists will age.** A new CLI version can need another folder, and a new tool can store its login in a place that is not listed. A list of denied places never proves that a secret is unreachable.
- **`worktree-gc` removes less right after an epic lands.** The 6 hours are on purpose. `--quiet-hours 0` turns them off for one run.
- **Scripts that call `archive-done` on `main` with several finished epics now stop.** They need `--epic-dir` or `--all`.
- **Existing backlog cards**: card 03 of `account_exposure_hardening_followups` lists ten more test files that read the host. Unit 7 covers the pool for all of them and leaves the rest of the card open. Card 05 of `dispatch_supervision_pool_and_full_auto_safety_followups` (slot guard) stays open as well.
- **Size limits**: `CRITICAL_RULES.md` and `dev-lifecycle/SKILL.md` are at their caps. New text goes to `references/`.
- **The epic runs on the code it changes.** The installed kit runs the reviews, so the sandbox protects other projects only after the plugin is updated. Until then, Kiro reviews of this epic use the hand-made sandbox from the last one.

## Shared Contract Warnings

None. The repository has no `shared-contracts/` directory.

## Non-Goals

- No sandbox for agents that write code, unless decision D1 says otherwise.
- No extra sandbox around Codex or Antigravity. They keep their own limits and may read files outside the project.
- No limit on the network, and no protection of source code from the provider that reviews it.
- No search for secrets inside files, build outputs or git history.
- No sandbox on Linux or Windows.
- No change to how project secrets reach the worker slots of an epic.
- No automatic removal of old temporary folders.

## Shipped Announcement

Reviews by Kiro and Claude now run in a sandbox. The reviewer can read the code and try things in its own copy, but it cannot change your projects, open your keys and logins, or find the signing files of the app. If the sandbox is not available, the review goes to another provider instead of running unprotected. Cleaning up is safer too: a folder that somebody is working in is kept, stopping the quota page no longer closes your browser, and finishing one epic leaves the others alone.

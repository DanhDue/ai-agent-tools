# Reviewer Isolation Design

- **Date**: 2026-12-25
- **PIC**: danhdue
- **Epic name**: `reviewer_isolation`
- **Scope**: Limit what an outside reviewer can change, keep a list of known secrets out of its reach, and stop the kit from deleting, killing or archiving things that belong to somebody else.
- **Source**: observations 2570, 2569, 2518, 2573, 2557, 2550, 2568, 2543 and the open part of 2540
- **Status**: Decisions D1 to D4 taken by Role 1.0 on 2026-12-25; waiting for Gate 1 approval

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem](#problem)
- [Decisions for Gate 1](#decisions-for-gate-1)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Implementation Order and Test Checklist](#implementation-order-and-test-checklist)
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
| Claude can run in the sandbox | True, with an exception, run | It logs in through the macOS keychain, so `security` and the keychain must stay available to it. With that exception it could not write to the main checkout or read `~/.ssh`. It also runs without write access to its own settings, hooks, skills and plugins, and when `login.keychain-db` is the only keychain file it can read. Two things were not tried: which entries it can get without a confirmation, and renewing its login inside the sandbox. |
| Pool cleanup removes a slot in which a worker runs (2569) | True, read | `cleanup_slots_report` checks for dirty and unmerged work only. `init` and `sync` already take `_slot_guard`. |
| Landing has the same gap | True, read | `cleanup_landed_worker_branches` in `integrate_branch.py` removes clean, merged slots with `--force`. |
| `worktree-gc` cannot see a session or job inside a worktree (2518) | True, read | Its only test for life is the kit's own heartbeat file. |
| The dashboard removes worktrees too | True, read | `_cleanup_epic_worktrees_if_clean` in `tasks_server.py` removes the clean epic worktree and its slots when an epic is cancelled with that option. It does not ask whether they are in use. |
| A review start can delete a worktree that a person made (2573) | True, run | In a throwaway repository, a detached worktree named `login-review-2` was removed together with an uncommitted file. The number in the name was taken for the pid of a dead review. |
| A killed review always leaves a copy that can be recognised | False, read | `review_worktree` deletes the marker first and the copy afterwards. A kill in between leaves a copy with its secrets and without a marker. |
| `sandbox-exec` starts inside every environment | False, run | It is refused with exit code 71 when the caller is already in a stricter sandbox. A trial start takes a few milliseconds. |
| Rules can hide files by name and still show example files and the review copy | True, run | Seven files were tried: `.env`, `secureFiles/` and a key store were refused, `.env.example` and the copy were readable. |
| Asking the system who works in a folder is slow | False, measured | A scan of all open files of the host took 0.38 s, a scan of working directories only 0.30 s. |
| A process that uses a worktree has its working directory there | False, run | A program with a log file open in the worktree, and a compiled program started from it, were missed by the scan of working directories. The scan of all open files saw both. |
| `lsof` reports every process | False, measured | It showed all 675 processes of the current user and none of the 237 processes of other users. |
| An empty answer of `lsof` means that nobody is there | False, run | Without permission it returned exit code 1 and no output, the same as for "nothing found". A working scan always lists the process that asks. |
| Stopping the quota server can kill its clients (2557) | True, read | `stop_server` sends SIGKILL to every pid that `lsof -ti :<port>` lists, browsers included. |
| `archive-done` archives every finished epic (2550) | True, read | The command takes no epic. |
| The ledgers are plain lists that only grow | True, measured | In three projects the committed ledgers are UTF-8 without duplicates, with a final line break. None of the 112 commits that were checked removed a line. |
| Ledger rows can be set aside and put back without loss | True, run | In a throwaway repository, a merge that a hook rejected left the file identical byte by byte. After a successful merge, the foreign row was the only uncommitted line and was not in the merge commit. |
| Landing refuses when the main checkout holds uncommitted ledger rows of other epics (2550) | True, read | `guard_checkout` stops, and its message asks to copy those rows onto the branch. |
| Claude is the author that the kit ships with | False, read | The default preset binds Gemini models. On this machine the personal configuration binds Claude models to all three roles. |
| The quota check calls Kiro ready although the plan lacks the model (2568) | True, read | It looks at credits only. `kiro-cli chat --list-models --format json` gives the offer in about two seconds. |
| The dashboard tests read the agent pool of the host (2543) | True, read | `_build_agy_pool_view` calls `pool_status()` without a home. |
| Tests reach the real keychain tool (2540) | True for two tests, measured | 339 Python files were run with a stand-in for `security` first on `PATH`. One test in `tests/test_tdp_pool_quota_sync.py` and one in `test_audit_account_block.py` called it, six calls in total. Both still passed. Two files that start the whole suite again were left out. |
| A pytest fixture reaches every suite of `verify.sh` | False, read | 36 suites run with `python -m unittest`, 33 of them outside `tests/`. They never load `tests/conftest.py`. |

## Problem

The kit hands its work to programs and sessions it does not control, and it cleans up after them. In both directions it relies on trust.

**A reviewer can do more than review.** An outside model reads the code of an epic. With Kiro and Claude, the only limit is the sentence in the prompt that asks for a read-only review. The copy it works in holds the project's signing files and configuration. The rest of the home folder is open to it: SSH keys, logins of other tools and the data of other accounts. Text inside the reviewed code could steer such a model.

This epic limits what the reviewer can change and which known secrets it can reach. It does not keep the source code from the provider that reviews it, and it does not close the network: the model is remote and has to read the code.

**A cleanup can hit somebody else.** Several commands decide by a name, a port number or a folder that something is theirs:

1. Pool cleanup, landing and the dashboard remove a clean slot while a worker reads in it.
2. `worktree-gc` removes a merged worktree while a session or a job uses it.
3. Every review start removes a detached worktree whose name happens to end in `-review-<number>`.
4. Stopping the quota server kills every program that is connected to it.
5. Finishing one epic archives the finished tasks of all epics, and asks to commit the ledger rows of others.

**A check can depend on the host.** The quota check calls Kiro ready when the account cannot use the model. Some tests read the accounts and the agent pool of the machine that runs them.

## Decisions for Gate 1

Role 1.0 chose on 2026-12-25: D1 = 2, D2 = 1, D3 = 1, D4 = 2. The other options stay in the table so that the choice can be understood later.

| # | Question | Chosen | Not chosen | Reason |
|---|---|---|---|---|
| D1 | Which runs go into the sandbox? | **2**: every review by Kiro or Claude, and every read-only dispatch of Kiro. | (1) Kiro reviews only. (3) Option 2, and also the agents that write code. | These are all the runs that should only read and that nothing stops from writing. Agents that write need the shared git folder and the caches of every toolchain, so their rules would be so wide that they protect little. |
| D2 | What may a reviewer read? | **1**: everything except a list of secret places and secret file names. | (2) Nothing in the home folder except a list of allowed places. | It works today with Kiro and Claude. Option 2 is stricter, but each toolchain, project and CLI version needs its own exceptions, and a missing one looks like a defect in the reviewed code. |
| D3 | What happens when the sandbox is not available? | **1**: the provider is skipped with the reason `sandbox unavailable`, and the next one is tried. No switch turns this off. | (2) As 1, with a switch in the personal configuration. (3) The review runs without a sandbox and prints a warning. | Role 1.0 asked for every Kiro review to run in a sandbox. A switch would be used on the first day it is convenient. Codex and Antigravity remain available, because they bring their own limits. |
| D4 | Which model does Kiro review with? | **2**: the catalogue gets an entry for `gpt-5.6-sol`, and only the personal configuration of this machine uses it, with effort high. The default that the kit ships does not change. | (1) Claude Opus everywhere, as today. (3) The entry also becomes the shipped default. | The kit prefers a reviewer from another model family than the author's. On this machine the author is Claude. The kit ships with Gemini authors, for whom Claude Opus already is another family. |

### Accepted Risk: What Stays Open for Claude

Claude reads its login from the macOS keychain, so its sandbox is weaker than Kiro's. Approving this spec accepts the following.

| What stays open | For whom | What could go wrong |
|---|---|---|
| The file `login.keychain-db` (read only), the `security` tool and the keychain services | Claude | A reviewer that follows an instruction hidden in the code can ask for any entry that macOS hands out without a confirmation, and send it away, because the network is open. Nobody has checked which entries those are. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN`, when they are set | Claude | The reviewer can read the login it runs with. |
| `KIRO_API_KEY`, when it is set | Kiro | The same. Kiro gets no keychain access at all. |

- All other keychain files stay closed for Claude, and it cannot write to the keychain folder.
- The review record names this exception each time (Unit 2), so it is visible without reading the rules.
- Whoever does not want the risk takes Claude out of the review priority. The other providers are not affected.
- Handing Claude its login in an environment variable might make the keychain exception unnecessary. This was not tried and is not part of this design.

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
| Ask the system for working directories only, and compare command lines | It misses a job that writes its log there and a program that was built there. A plain text comparison takes `epic-slot-1` for `epic`. | Rejected after a trial. |
| Ask the system for all open files, compare whole path parts, and wait for a quiet period | It sees terminals, jobs, programs and other sessions. It costs 0.1 s more. Six idle worktrees were not reported by mistake while an editor had their repository open. | Chosen. |
| Read the environment of every process | It would also find a job that uses the folder only through `PYTHONPATH`. It reads the secrets of other programs. | Rejected. The quiet period covers part of this case. |

## Design

### Structural Inventory

- **New files**: `scripts/reviewer_sandbox.py` (starts a CLI in the sandbox), `scripts/reviewer_sandbox.sb` (the rules) and a folder `tests/host_guard/` with a stand-in for `security`.
- **New shared functions**: "is somebody using this worktree", used by every command that removes a worktree of somebody else; and "is this the copy of a dead review", used by the review start and by `worktree-gc`.
- **New command options**: `archive-done --epic-dir <name>` and `--all`; `worktree-gc --quiet-hours <n>`; `integrate_branch.py restore-ledgers`, which finishes an interrupted landing (Unit 5).
- **New report values**: `IN_USE_PROTECTED` in `worktree-gc`, `preserved_in_use` in the pool cleanup and landing reports, `skipped_in_use` in the dashboard's report, `sandbox unavailable` and `model not offered` as reasons for skipping a provider.
- **New lines in a review record**: `- **Sandbox**:` and `- **Secrets**:` (Unit 2).
- **New catalogue entry**: a Kiro alias for `gpt-5.6-sol`.
- **Stored state**: one more field in the existing marker file, and a set-aside folder for ledger rows that stays only after a failure. The next section lists both.
- **No** new service and no new background job.

```mermaid
flowchart TD
    COPY["Review copy: marker first, then caches and secret files"] --> CHECKS["Checks before the review"]
    CHECKS --> STRIP["Remove secret files from the copy"]
    STRIP --> PICK{"Which CLI?"}
    PICK -->|"Kiro or Claude"| READY{"Sandbox available?"}
    PICK -->|"Codex or Antigravity"| OWN["Limits of the CLI itself"]
    READY -->|yes| BOX["CLI under sandbox-exec"]
    READY -->|no| NEXT["Skip: sandbox unavailable, try the next provider"]
    BOX --> RECORD["Review record names the sandbox and the removed secrets"]
    OWN --> RECORD
    RECORD --> GONE["Remove the copy together with its marker"]
```

### Files on Disk and Their Lifetime

There is one marker file, not two. `.d3nexus_review_worktree` lies in the review copy, and Unit 3 reads it to recognise the copy of a dead review. Unit 2 works in the same copy, but it writes no marker of its own.

| What | Created | Removed | After a kill |
|---|---|---|---|
| **Marker** `.d3nexus_review_worktree` in the review copy | Right after `git worktree add`, before any cache or secret is copied | Only together with the copy. Today it is deleted first; this changes. | It is still there, so the next review start or `worktree-gc` removes the copy. |
| **Secret files** in the review copy | With the caches, for the checks | Before the first reviewer starts (Unit 2) | They stay until the copy is removed. The marker is older than they are, so the copy is always recognised. |
| **Private temporary folder** `d3nexus-review-*` in the system's temporary folder | Before a sandboxed CLI starts | When the CLI ends, also after an error or a timeout | It stays, as other temporary folders do. The runner puts no secret into it. |
| **Ledger set-aside** `<git common dir>/d3nexus/ledger-set-aside/<time>-<pid>/` with the original files and a `manifest.json` (path, SHA-256, base commit, verified commit) | Before a landing touches the ledger files (Unit 5) | After the rows are back and checked | It stays. The next landing refuses and names `restore-ledgers`. |

The marker is one line of JSON: `{"kind": "review_worktree", "owner_pid": 123, "owner_started": "<start time>"}`. The field `owner_started` is new. It protects against a pid that the system has given to another program.

A folder is the copy of a dead review only when all of this holds:

1. The marker is a regular file, can be read, and `kind` is `review_worktree`.
2. `owner_pid` equals the number at the end of the folder name.
3. No process with this pid is running, or it started at another time than `owner_started`.

When the start time of a running process cannot be read, the folder stays. A marker without `owner_started` comes from an older kit and is judged by the pid alone. A folder that fails this test is not a review copy, and the normal rules for worktrees apply to it. If such a folder already has the name that a new review needs, the review stops and names it. The sandbox does not let a reviewer write the marker.

### Unit 1: Reviewers Run in a Sandbox

`reviewer_sandbox.py` takes a command, its environment and the folder that may be written. It returns the same command behind `sandbox-exec`, with a private temporary folder and the real home. The three places that start a CLI use it as the last step: the review runner, the direct dispatcher and the lifecycle runner. Decision D1 says which runs are covered.

**Writing** is denied everywhere except:

- the review copy without its marker; a read-only dispatch gets no writable folder at all;
- the private temporary folder, and the fixed place where macOS `mktemp` writes;
- the folders in which the CLI keeps its sessions and refreshes its login. The settings, hooks, skills, agents, commands and plugins in those folders stay read-only, so a reviewer cannot change how later sessions behave.

**Reading** is allowed except for:

- keychains, SSH and GPG keys, cloud, container and package registry logins, shell history and shell start files, browser profiles;
- `antigravity_homes`, the configuration folders of the other agent CLIs, the temporary folders of other agent sessions, and `~/.d3nexus` except `personas.json`;
- outside the review copy, files with the names from the list in Unit 2.

**Starting** these programs is denied: `security`, `ssh`, `osascript`, `launchctl`, `gh`, and git's network and credential helpers. The keychain services are denied too. For Claude, the exception under [Accepted Risk](#accepted-risk-what-stays-open-for-claude) applies.

**Signals** reach only processes in the same sandbox.

**Environment variables** that carry a secret are removed before the start. A name counts when it ends in `TOKEN`, `SECRET`, `PASSWORD`, `PASSPHRASE`, `PASS`, `PAT`, `API_KEY`, `ACCESS_KEY`, `PRIVATE_KEY`, `CREDENTIALS`, `DATABASE_URL` or `DSN`. The login variables under Accepted Risk are kept by their exact name, and only for the CLI they belong to. A login through a cloud provider is not supported in the sandbox.

**Claude's login must not expire during a review**, because the sandbox may keep Claude from storing a renewed one. Before the start, the runner checks that the login stays valid for longer than the time limit of the run, which is 30 minutes by default. If it does not, the runner renews it outside the sandbox with the function that the quota check already uses. If that fails, Claude is skipped with this reason.

The review instructions say that a command which fails with `Operation not permitted` was stopped by the sandbox and is not a finding.

What also stays open, on purpose:

- The network, and the source code, because the model is remote and has to read the code.
- The sessions that the reviewer's own CLI has stored for other projects.
- Hooks and tool servers that the reviewed project configures. They load as today, but inside the sandbox.
- `~/.claude.json`, in which Claude keeps its tool server list. Claude must be able to write it.

### Unit 2: No Secrets in the Review Copy

One list names the files that hold secrets: `secureFiles/`, `.env` and `.env.*`, `key.properties`, `local.properties`, `*.xcconfig`, `google-services.json`, `GoogleService-Info.plist`, `*.jks`, `*.keystore`, `*.p12`, `*.p8` and `*.mobileprovision`. Example files such as `.env.example` are not on it.

After the checks and before the first reviewer starts, the runner removes every untracked file or folder in the copy whose name is on the list. It removes a symlink itself and never follows it. Tracked files stay, because they are part of the reviewed commit. This applies to all four providers. When a listed file cannot be removed, the review stops.

**Limit.** The checks run before the removal, so they can copy a secret to another place. Unit 2 does not look into file contents, and these places can still hold a value:

- the caches that were copied from the main checkout, such as `target`, `.gradle`, `.build` and `.dart_tool`;
- files that the checks wrote: reports, logs and app bundles;
- the text output of the checks. It is part of the instructions to the reviewer, so it reaches every provider, sandboxed or not.

The review record says this each time, with counts and folder names but never with file paths or values:

| Line | Content |
|---|---|
| `- **Sandbox**:` | `sandbox-exec` for Kiro; `sandbox-exec; open: login keychain` for Claude, followed by the names of the login variables that were kept; `provider limits` for Codex and Antigravity |
| `- **Secrets**:` | `3 removed by name; not searched: target, .gradle, files and output of the checks`, or `none copied` when the copy was made without caches |

Older records without these lines stay valid.

### Unit 3: A Worktree in Use Is Not Removed

One function answers whether somebody uses a worktree. It asks the system twice: `lsof` for all open files, and `ps` for the command lines.

**Yes** means that at least one of these is true:

- A process has its working directory, an open file or its own program file inside the worktree.
- The command line of a process names the absolute path of the worktree, or `.worktrees/<name>` when the process works in the same repository.

**Fewer false alarms:**

- Paths are resolved first and compared part by part, so `epic-slot-1` is not taken for `epic`.
- The command lines of the calling process and its parents do not count. Their working directories do.
- Reports show the pid and the program name, never the full command line, because it can hold a secret.

**Fewer misses:**

- `lsof` runs with a UTF-8 locale, and escaped characters are decoded, so a path with accents is found.
- A worktree whose HEAD moved within the last 6 hours counts as in use in `worktree-gc`. The time comes from git's log of HEAD, because `git status` changes the time of the index.
- The question is asked again right before the removal.

**When the system gives no usable answer**, the result is "unknown", and nothing is removed:

| Answer of `lsof` | Meaning |
|---|---|
| Exit code 0, and the asking process is in the list | Usable |
| Exit code 0, but the asking process is missing | Not usable, the permission is limited |
| Another exit code, with or without output | Not usable |
| No answer within 10 seconds, or no `lsof` on the host | Not usable |

An answer that is not usable is asked for once more. After that, the worktree is kept with the reason `cannot check`, followed by the cause. A failing `ps` is treated the same way.

**What it cannot see:** open files of other users, and a job that uses the worktree only through an environment variable while it has no file open there. The quiet period covers a part of this.

| Command | Change |
|---|---|
| Pool `cleanup` | Takes the slot's write lock before the checks and holds it until folder and branch are gone. A slot in use is reported as `preserved_in_use`. This also holds with `--discard-unmerged`. |
| Landing | The same, for the slots of the landed epic. The landing itself still succeeds. |
| `worktree-gc` | Reports `IN_USE_PROTECTED` with the pid and program, or with the time of the last activity. `--quiet-hours` changes the 6 hours. |
| Dashboard, when an epic is cancelled with its worktree | A worktree in use is kept and listed under `skipped_in_use`. |
| Review start, and the review rule of `worktree-gc` | Removes only the copy of a dead review, as defined by the marker. No question about use is needed, because its owner is gone. |

There is no option that removes a worktree in use. Whoever wants that ends the process first.

### Unit 4: Stopping the Quota Server Stops Only the Server

The server is the process that listens on the port. Both `get_server_pid` and `stop_server` ask for listeners only (`lsof -nP -iTCP:<port> -sTCP:LISTEN -t`). A pid from the pid file counts only when that process listens on the port, so an old file cannot point at an unrelated program. Each pid passes the existing protection check. It gets SIGTERM first. SIGKILL follows only when it does not end and still listens on the port at that moment.

Here, exit code 1 without output is a normal answer: nobody listens. When `lsof` is missing or does not answer, the command says that it cannot tell, and stops nothing.

### Unit 5: Stage 4 Touches One Epic

**Archive.** `archive-done` archives the epic of the current `epic/<slug>` branch. `--epic-dir` names another one, and `--all` keeps today's behaviour. On any other branch without an option, it archives when exactly one epic is finished; otherwise it lists them and stops. The skill texts and the integrator brief pass `--epic-dir`.

**Merge subject.** `rebase --strategy merge` writes `[<EPIC>] Merge <base> into <branch>` instead of git's default text.

**Ledger rows of other epics.** The main checkout can hold uncommitted ledger rows of other epics. `land` sets them aside, merges, and puts them back as uncommitted rows. It does so only when all of these conditions hold:

| Condition | Why |
|---|---|
| Only `.devtool/*LEDGER.md` files collide, and nothing is staged | Every other file needs a decision by a person. |
| The files are tracked, regular files, not symlinks | The original can be restored exactly. |
| The committed version, the working copy and the version of the branch are UTF-8 without NUL bytes or a byte order mark, with LF line ends and a final line break | Rows can be compared and joined without changing a byte. |
| The uncommitted change only adds rows; all committed rows are there in the same order | A changed or deleted row is somebody's edit, not a foreign row. |
| No set-aside is left over from an earlier landing | It would mean that rows are still waiting. |
| Both ledger locks are free within 10 seconds | No other command writes at the same time. |

If one of them fails, `land` refuses with exit code 3 as today and has changed nothing. The message names the condition and gives a recipe that keeps the rows out of the epic's commit.

The steps:

1. Take the ledger locks in the order that the kit already uses. Save the original bytes and the manifest, read them back and compare the hash. Restore the committed version. Release the locks.
2. Merge, and run the existing check of the result.
3. Take the locks again. Join the rows with `git merge-file --union`. Rows that the landing already contains are left out first, so none appears twice.
4. Check the result: all landed rows are there in order, each foreign row is there once and unchanged, there is no conflict marker, HEAD has not moved, and nothing is staged. Then replace the file in one step and delete the set-aside.

What happens when something fails:

| Failure | Result |
|---|---|
| In step 1 | The original bytes are written back if the file was touched. Exit code 3. |
| The merge fails or a hook rejects it | The merge is aborted, the original bytes are written back, and the hash is compared. Exit code 1. |
| The check after the merge fails | The base branch goes back as today, then the original bytes are written back. Exit code 4. |
| Another program changed the ledger in the meantime | Its version is never overwritten. The missing rows are added to it, with the checks of step 4. |
| The rows cannot be put back, or step 4 finds a mistake | The landing stays, with exit code 0. The report carries a warning with the path of the set-aside and names `restore-ledgers`. |
| The program is killed | The set-aside stays. The next landing refuses and names `restore-ledgers`. |

`restore-ledgers` runs steps 3 and 4 for a set-aside that was left over. It never copies the saved file over the current one, because the merge may have landed before the kill, and its rows would be lost. It adds only the rows that are missing. When nothing has landed, the result equals the saved file byte by byte.

### Unit 6: Kiro Is Ready Only When It Offers the Model

The two quota checks, in the review runner and in `dev_config.py`, ask Kiro for its models once per run. A bound model that is missing gives `model not offered`, and the next provider is tried. When the list cannot be read, the check decides by credits, as today. A dispatch that ends with `InvalidModelError` or "is not available" is classified as `model_unavailable`, so it is reported as a provider problem and not as a failed task.

For decision D4, the catalogue gets the new entry and the shipped presets stay as they are. The personal configuration of this machine is changed once with the existing `dev-config` command, after the epic has landed and the plugin is updated.

### Unit 7: Tests Do Not Read the Host

- **Agent pool**: the dashboard passes a home to `pool_status()` that tests can set. The shared fixture in `tests/conftest.py` points it at an empty folder.
- **Refresh session**: the five tests that need real profile folders build their own.
- **Keychain**: `tests/host_guard/security` is a stand-in that writes one line to a log, never starts the real tool, and fails. It is used in two places, because one does not reach all suites:
  - The pytest fixture puts it first on `PATH` and fails the test that called it.
  - `run_suite` in `verify.sh` does the same for the suites that run with `unittest`. A suite with an entry in the log counts as failed, even when its own tests pass.
- The two tests found by the measurement get stand-ins of their own. No kit script calls the tool by its full path, so the guard sees every call. A test keeps it that way.

## Error Handling

Failures of the ledger steps are listed in Unit 5, unusable answers of `lsof` in Unit 3 and Unit 4.

| Situation | Behaviour |
|---|---|
| `sandbox-exec` is missing, or refuses to start because the caller is already in a stricter sandbox | One short trial before the first launch finds out. The provider is skipped (decision D3). A read-only dispatch of Kiro ends as `model_unavailable` with the same reason. |
| A CLI update writes to a new place | The CLI fails, and the next provider is tried. The log shows the refused path when the CLI prints it. |
| Claude's login would expire during the review and cannot be renewed | Claude is skipped, and the next provider is tried. |
| A secret file cannot be removed from the copy | The review stops before any reviewer starts. |
| The runner is killed during a review | The copy keeps its marker, so the next review start removes it. Until then, secret files that were not removed yet stay on the disk of this machine. |
| A slot is in use while an epic lands | The merge stays. The report names the slot, and a later `cleanup` removes it. |
| The listener on the quota port is a protected process | It is left alone, and the command says so instead of reporting success. |

## Testing

- Each row of the checklist below starts as a failing test. The reproduction of 2573 becomes the first test of its case.
- Every test sets `HOME` and `REAL_HOME` to a temporary folder. None may touch the host's `~/.d3nexus/`, keychains or profile folders, and none starts a real agent.
- Sandbox probes use a small stub program in place of a CLI, under the real `sandbox-exec`. The secret places are built in the temporary home. Forbidden programs are called only in a harmless form such as `security help`. These probes call the real programs by their full path, on purpose and only inside the sandbox.
- Sandbox probes are skipped with a visible reason when the host is not macOS or when the test run is itself in a sandbox. Gate 4 on this machine must show them as run.

## Implementation Order and Test Checklist

The work is done in three steps on one epic branch, each with one or more commits. A step starts when all rows of the step before are green. No row needs code of a later step. `scripts/verify.sh` runs in full after step 1, because step 1 changes how it runs, and again at Gate 4.

Unit 6 was not named in the requested order. It opens step 3, because it changes the same provider checks as Unit 1, and the manual check needs its model entry.

The design stage turns each row into a scenario with the prefix `RVI`.

### Step 1: Test Fixtures

| ID | Unit | Level | What is tested | Expected |
|---|---|---|---|---|
| 7-1 | 7 | Host isolation | The dashboard suites run twice, with an empty agent pool and with one that says `exhausted` in the outer home | Same result both times |
| 7-2 | 7 | Host isolation | The refresh suite runs with an empty home | The five tests pass |
| 7-3 | 7 | Host isolation | A pytest test calls `security` | This test fails and names the call; the real tool is not started |
| 7-4 | 7 | Integration | A `unittest` suite started by `verify.sh` calls `security`, and its own tests pass | The suite counts as failed |
| 7-5 | 7 | Host isolation | The two known tests run with their own stand-ins | They pass, and the guard's log is empty |
| 7-6 | 7 | Unit | Search of the kit's scripts for the full path of the tool | No match |
| 7-7 | 7 | Integration | `scripts/verify.sh` in full | No suite has an entry in the guard's log |

### Step 2: Guards for Cleanup and Merge

| ID | Unit | Level | What is tested | Expected |
|---|---|---|---|---|
| 3-1 | 3 | Unit | Path comparison: `epic` and `epic-slot-1`, a path through a symlink, a path with spaces, a path with accents in escaped form | Only the right worktree matches |
| 3-2 | 3 | Unit | Each unusable answer of `lsof`, and a failing `ps` | Asked twice, then kept with `cannot check` |
| 3-3 | 3 | Integration | A real process with its working directory inside; one with an open file; a compiled program started from there; one that only names the path | Each counts as in use; the report shows pid and program name only |
| 3-4 | 3 | Integration | The caller names the path in its own command line; the caller stands in the worktree | Not in use; in use |
| 3-5 | 3 | Integration | Pool cleanup with a held slot lock, and with a clean slot in use, also with `--discard-unmerged` | `preserved_in_use`; folder and branch are there |
| 3-6 | 3 | Integration | A process starts between the first question and the removal | Kept |
| 3-7 | 3 | Integration | Landing while a slot is in use; `cleanup` after the process ended | Exit code 0 and the slot is named; then it is removed |
| 3-8 | 3 | Integration | `worktree-gc` with a HEAD that moved 1 hour ago, 7 hours ago, and with `--quiet-hours 0` | Kept; removed; removed |
| 3-9 | 3 | Integration | Cancelling an epic in the dashboard while its worktree is in use | Kept and listed under `skipped_in_use` |
| 3-10 | 3 | Integration | Reproduction of 2573: a detached worktree `login-review-2` with an uncommitted file | Kept by the review start and by `worktree-gc` |
| 3-11 | 3 | Unit | Marker: wrong `kind`, other pid than in the name, not readable, a symlink, other start time, unknown start time, old format | Decision as defined under Files on Disk; both callers use the same function |
| 3-12 | 3 | Integration | The owner of a review copy is killed before the marker, after the caches and during the removal | A copy with secrets always has its marker, and the next review start removes it |
| 4-1 | 4 | Integration | Stop the server while a client is connected | The server ends, the client lives |
| 4-2 | 4 | Unit | The pid file names a running program that does not listen | It is not reported as the server and gets no signal |
| 4-3 | 4 | Unit | Exit code 1 without output; `lsof` missing; `lsof` too slow | "Not running"; "cannot tell" for the other two, and no signal |
| 4-4 | 4 | Integration | A server that ignores SIGTERM; a port that another program takes over before SIGKILL | SIGKILL; no SIGKILL |
| 4-5 | 4 | Unit | The listener is a protected process | Left alone, and the command says so |
| 5-1 | 5 | Integration | Two finished epics: on the branch of one, on `main`, with `--epic-dir`, with `--all` | One archived; a list and a stop; the named one; both |
| 5-2 | 5 | Integration | Foreign rows in both ledgers, and one of them is also in the landing | Each row is there once, uncommitted, and not in the merge commit; the set-aside is gone |
| 5-3 | 5 | Integration | A hook rejects the merge | Exit code 1, HEAD unchanged, the files have the same SHA-256 as before |
| 5-4 | 5 | Integration | The check after the merge fails | Exit code 4, the base is back, the files have the same SHA-256 as before |
| 5-5 | 5 | Unit | Each broken condition: changed row, deleted row, staged change, symlink, untracked file, CRLF, byte order mark, invalid UTF-8, NUL, no final line break, another colliding file, a left-over set-aside, a held lock | Exit code 3, nothing changed, the message names the condition |
| 5-6 | 5 | Integration | Another program adds a row while the landing runs | This row and the foreign rows are all there |
| 5-7 | 5 | Integration | The rows cannot be put back | Exit code 0, a warning that names the set-aside and `restore-ledgers`; the set-aside is complete |
| 5-8 | 5 | Integration | The program is killed after setting aside, after the merge, and after the rows are back; then `land` runs again; then `restore-ledgers` | `land` refuses each time. `restore-ledgers` gives the same bytes in the first case, and all landed and foreign rows once in the other two |
| 5-9 | 5 | Unit | Subject of `rebase --strategy merge` | `[<EPIC>] Merge <base> into <branch>` |

### Step 3: Model Check, Sandbox and Secrets

| ID | Unit | Level | What is tested | Expected |
|---|---|---|---|---|
| 6-1 | 6 | Unit | Kiro's list contains the model, lacks it, cannot be read | Ready; `model not offered`; decision by credits |
| 6-2 | 6 | Unit | Several checks in one run | The list is asked for once |
| 6-3 | 6 | Unit | A dispatch ends with `InvalidModelError` or "is not available" | `model_unavailable` |
| 6-4 | 6 | Unit | The new alias, and the shipped presets | The alias resolves; the presets are unchanged |
| 1-1 | 1 | Sandbox probe | Writing to the main checkout, the shared git folder, the home, the CLI's settings and hooks, and the marker; writing to the copy and the private folder | Refused; allowed |
| 1-2 | 1 | Sandbox probe | Reading each secret place, `antigravity_homes`, and listed names outside the copy; reading source code, `.env.example` and `personas.json` | Refused; allowed |
| 1-3 | 1 | Sandbox probe | Starting each forbidden program under Kiro's rules, and `security help` under Claude's rules | Refused; allowed |
| 1-4 | 1 | Sandbox probe | Claude's rules: `login.keychain-db`, another keychain file, writing to the keychain folder, all in the temporary home | Readable; refused; refused |
| 1-5 | 1 | Sandbox probe | A signal to a process outside and to an own child; a forbidden write by a grandchild | Refused; allowed; refused |
| 1-6 | 1 | Sandbox probe | A read-only dispatch writes to its working folder | Refused |
| 1-7 | 1 | Unit | Each name ending; the login variables of both CLIs | Removed; kept only for the CLI they belong to |
| 1-8 | 1 | Unit | The sandbox is missing or refuses to start | `sandbox unavailable`, the next provider is tried; a read-only Kiro dispatch ends as `model_unavailable`; no option changes this |
| 1-9 | 1 | Integration | Each of the three starting places, for each provider and mode | The runs of D1 go through the sandbox, no other run does |
| 1-10 | 1 | Unit | The private folder after success, error and timeout | Gone |
| 1-11 | 1 | Unit | Claude's login: valid long enough, expiring soon, not renewable | Starts; is renewed before the start; Claude is skipped |
| 2-1 | 2 | Integration | A stub check, then a stub reviewer, for all four providers | The check sees the secret files, the reviewer does not |
| 2-2 | 2 | Unit | A secret in a subfolder, `.env.example`, a tracked file with a listed name, a symlink that leaves the copy | Removed; stays; stays; the link is gone and its target untouched |
| 2-3 | 2 | Unit | A listed file cannot be removed | The review stops, and no reviewer starts |
| 2-4 | 2 | Unit | Record lines for each provider, with and without caches; an old record without them | Counts and folder names only; the old record is read as before |
| 2-5 | 2 | Integration | A check copies a secret into a cache folder | The record names this folder as not searched |

### Manual Check Before Gate 5

These rows use real accounts and quota, so no automatic suite runs them. They start from the epic's worktree, because the installed kit does not have the sandbox yet.

| ID | What is done | Expected |
|---|---|---|
| M-1 | `dev_config.py quota-check`, and the numbers are written down | Kiro has at least 70 credits, because the last rounds used 47 to 67. Claude has at least 15 % of its 5-hour window and more than 2 % of its week. |
| M-2 | One real Kiro review with `gpt-5.6-sol` | A valid verdict; the record shows `sandbox-exec` and the `Secrets` line |
| M-3 | One real Claude review | The same, and the record names the login keychain as open |
| M-4 | `git status` of the main checkout and the list of worktrees, before and after | No difference |
| M-5 | A new Claude session outside the sandbox | It is still logged in |

If the quota is not enough, the Gate 5 summary says "not run" for these rows. A row that was not run is never reported as passed.

## Existing Tests That Change

Found by searching the tests, not by a trial. The design stage confirms the list on a prototype. All paths start at the root of the repository. Three of the files are not under `tests/`; they lie next to the scripts they test.

| Test | Step | Why it may change |
|---|---|---|
| `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_awso_end_to_end_acceptance.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | 2 | Their merged worktrees are seconds old, so the quiet period would protect them. Some may use a review folder without a marker. The last one also compares the whole content of the marker, which gets a field. |
| `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_rsdh_orchestration.py` | 2 | They check the report of the pool cleanup, which gets a value. |
| `tests/test_ohk_worktree_and_pool.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_tto_docs_and_slimming.py` | 2 | They name `archive-done` in a call or in a text. |
| `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `tests/test_gpr_pre_review_receipt_integration.py` | 2 | They land a branch or read the ledgers. They are expected to pass as they are. |
| `tests/test_tasks_ui_epic_execution_tabs.py` | 2 | It checks which worktrees the dashboard removes. |
| `tests/test_agy_quota.py` | 2 | `test_get_server_pid_reads_valid_pid` expects any live pid from the pid file. The new rule also asks that it listens on the port. |
| `skills/refresh-session/resources/scripts/test_refresh_session.py` | 1 | Five tests get their own profile folders. |
| `tests/test_tdp_pool_quota_sync.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py` | 1 | One test each gets its own stand-in for `security`. |
| `tests/test_ghc_docs_and_rules.py` | 1 | It compares a line of `verify.sh`. |

`tests/test_fpg_dispatch_and_quota.py`, `tests/test_agy_effortless_models.py` and `skills/dev-implementation/resources/scripts/test_run_external_review.py` pin the Kiro command. The sandbox is added after that command is built, so they are expected to pass as they are.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2570 | resolved | |
| 2569 | resolved | |
| 2518 | partial | Not seen: open files of other users, and a job that uses a worktree only through an environment variable after the quiet period. |
| 2573 | resolved | |
| 2557 | resolved | |
| 2550 | resolved | |
| 2568 | resolved | |
| 2543 | resolved | |
| 2540 | resolved | |

## Dependencies and Risks

- **Order**: the epic starts from `main` at `08a48225` or later. Epics A, B and C have landed there.
- **`sandbox-exec` is marked as deprecated by Apple.** It works on the current macOS, and other tools rely on it. If it goes away, decision D3 stops Kiro and Claude reviews; it does not run them unprotected.
- **Claude's keychain exception is a real gap.** It is described under [Accepted Risk](#accepted-risk-what-stays-open-for-claude).
- **A reviewer cannot run every test.** Gradle, Xcode and Flutter write to caches in the home folder, so their commands are expected to fail in the sandbox. The reviewer still gets the results of the checks that ran before it. 76 Python tests of the last epic ran in the sandbox without a problem.
- **The kit's lists will age.** A new CLI version can need another folder, and a new tool can store its login in a place that is not listed. A list of denied places never proves that a secret is unreachable.
- **`worktree-gc` removes less right after an epic lands.** The 6 hours are on purpose. `--quiet-hours 0` turns them off for one run.
- **A host without a working `lsof` keeps its worktrees.** Nothing is removed by mistake, but disk space is not freed either. The report gives the reason.
- **Scripts that call `archive-done` on `main` with several finished epics now stop.** They need `--epic-dir` or `--all`.
- **Existing backlog cards**: card 03 of `account_exposure_hardening_followups` lists ten more test files that read the host. Unit 7 covers the pool for all of them and leaves the rest of the card open. Card 05 of `dispatch_supervision_pool_and_full_auto_safety_followups` (slot guard) stays open as well.
- **Size limits**: `CRITICAL_RULES.md` and `dev-lifecycle/SKILL.md` are at their caps. New text goes to `references/`.
- **The epic runs on the code it changes.** The installed kit runs the reviews, so the sandbox protects other projects only after the plugin is updated. Until then, Kiro reviews of this epic use the hand-made sandbox from the last one.

## Shared Contract Warnings

None. The repository has no `shared-contracts/` directory.

## Non-Goals

- No sandbox for agents that write code (decision D1).
- No extra sandbox around Codex or Antigravity. They keep their own limits and may read files outside the project.
- No protection of the source code from the provider that reviews it. Every provider receives the code, the instructions and the output of the checks.
- No limit on the network. What a reviewer can read, it can also send away.
- No closing of the keychain exception for Claude.
- No search for secrets inside files, build outputs, the output of the checks or git history.
- No change of the reviewer model that the kit ships (decision D4).
- No sandbox on Linux or Windows.
- No change to how project secrets reach the worker slots of an epic.
- No automatic removal of old temporary folders.

## Shipped Announcement

Reviews by Kiro and Claude now run in a sandbox. The reviewer can read the code and try things in its own copy, but it cannot change your projects. Known secret files, such as signing files and environment files, are removed from the copy before any reviewer starts, and the usual places for keys and logins are closed to Kiro and Claude. Three limits remain. The provider still receives the source code, and the network stays open. Claude can still reach your login keychain, because it logs in through it. A secret that a build has copied into its own output is not found. If the sandbox is not available, the review goes to another provider instead of running unprotected.

Cleaning up is safer too. A folder that somebody is working in is kept, stopping the quota page no longer closes your browser, and finishing one epic leaves the others alone.

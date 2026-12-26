# Reviewer Isolation — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "HOME" and "REAL_HOME". "A repository" is a temporary git repository on the branch "main" with the file "src/app.py" and a ".gitignore" for ".worktrees/", "secureFiles/" and the files that the kit itself keeps out of git (".devtool/state/", ".devtool/logs/", ".devtool/assistant_state.md" and ".devtool/.memory.lock"); "the worktree" is its linked worktree ".worktrees/demo" on the branch "epic/demo". "The guard" is the program "tests/host_guard/security", which stands in for the keychain tool of macOS, and "its log" is the file that the variable "D3NEXUS_HOST_GUARD_LOG" names. "worktree-gc" is "scripts/worktree_gc.py --repo-root <repository> --json", and "the pool cleanup" is "manage_worker_pool.py cleanup --epic-dir demo --epic-slug demo" in the repository. "The marker" is the file ".d3nexus_review_worktree". "The quota server" is a small program whose file is named "agy_quota.py" and that listens on a free port of the test. "land" is "integrate_branch.py land --base main --no-fetch" in the worktree, and "the set-aside folder" is "d3nexus/ledger-set-aside" in the git common directory. "The two ledgers" are ".devtool/GATE_LEDGER.md" and ".devtool/PROJECT_LEDGER.md"; "a foreign row" is an uncommitted row of another epic that the main checkout adds to one of them.

"A stub CLI" is a shell script named "kiro-cli", "claude", "codex" or "agy" that does what the scenario says in place of the real program. "The sandbox" is "reviewer_sandbox.sandboxed" with the real "sandbox-exec". A scenario that needs it is skipped with a visible reason when the host is not macOS, or when the test itself runs in a sandbox. "Refused" means that the command ends with an exit code other than 0 and that nothing was changed or shown. "Kiro's rules" and "Claude's rules" are the sandbox for the stub "kiro-cli" and for the stub "claude". "The review copy" is the worktree that the review runner creates for one review. No scenario starts a real agent, reads a keychain of the host or reads the host's "~/.d3nexus/".

## Happy Path (HP)

```gherkin
Scenario: [RVI-HP-01] [Tier C - Integration] the two tests that called the keychain tool bring their own stand-in
Given the files "tests/test_tdp_pool_quota_sync.py" and "skills/audit-account-block/resources/scripts/test_audit_account_block.py", an empty temporary home, and the guard first on "PATH"
When each file runs in a process of its own, the first with pytest and the second with Python
Then both exit 0, and no log of the guard exists

Scenario: [RVI-HP-02] [Tier C - Integration] every kind of use of a worktree is found
Given the worktree and four processes that run one after another: one that works in it, one that works in "/" and has the file "job.log" open there, a program that was compiled into the worktree and works in "/", and one that works in "/" and has the arguments "hunter2" and the absolute path of the worktree
When "in_use" asks about the worktree while each process runs, and once more after each has ended
Then the four answers are "in use by <pid> (<program>)" with the process number and the program name of the process, none contains "hunter2" or a "/", and each answer after the end is None

Scenario: [RVI-HP-03] [Tier C - Integration] stopping the quota server leaves its clients alone
Given the quota server and another process that holds an open connection to it
When "stop_server" runs for its port
Then it returns True, the server has ended, and the other process still runs

Scenario: [RVI-HP-04] [Tier C - Integration] a worktree that only looks like a review copy stays
Given a repository with the detached worktree ".worktrees/login-review-2" that has no marker and holds the uncommitted file "notes.txt"
When a review copy is created and removed with "review_worktree", and "worktree-gc --apply --quiet-hours 0" runs
Then "notes.txt" still holds its text, the worktree is still registered, and the report lists it as "DIRTY_PROTECTED" with the reason "uncommitted_changes"

Scenario: [RVI-HP-05] [Tier C - Integration] a landing keeps the ledger rows of other epics out of its commit
Given a verified branch that adds one row to each of the two ledgers, and a main checkout with two foreign rows in the first ledger and one in the second, where the branch also contains one of the two rows
When "land" runs
Then it exits 0, each foreign row stands exactly once in its ledger, the uncommitted change of the main checkout consists of the two rows that the branch lacks, the merge commit contains neither of them, and the set-aside folder is empty

Scenario: [RVI-HP-06] [Tier C - Integration] a merge of the base into the branch follows the commit format
Given the branch "epic/demo_feature" and one newer commit on "main"
When "integrate_branch.py rebase --strategy merge --base main --no-fetch" runs in the worktree of the branch
Then it exits 0, and the subject of HEAD is "[DEMO_FEATURE] Merge main into epic/demo_feature"

Scenario: [RVI-HP-07] [Tier C - Integration] the catalogue offers the new Kiro model and the shipped presets do not use it
Given the shipped file "scripts/personas.default.json" and a personal configuration in the temporary home that binds "ai_architect_reviewer" to "kiro-sol" with the effort "high"
When "dev_config.py resolve ai_architect_reviewer --format json" runs with and without the personal configuration
Then the first answer has the CLI "kiro" and the model "gpt-5.6-sol", the second has the CLI "agy", and no preset of the file names "kiro-sol"

Scenario: [RVI-HP-08] [Tier C - Integration] a sandboxed CLI reads the code and none of the listed secrets
Given a temporary home with one file in each secret place of the rules, among them "Library/Keychains/other.keychain-db", "antigravity_homes/p/x", ".d3nexus/agy_profiles.json", ".ssh/id", ".aws/credentials", ".aws/sso/cache/other.json", ".zshrc.backup-1", ".zsh_history" and ".codex/auth.json", and a main checkout with "src/app.py", ".env.example", ".env", "secureFiles/key.jks", "app/local.properties" and "ios/A.xcconfig"
When the stub of each CLI reads every one of these files, "src/app.py" of the review copy and "~/.d3nexus/personas.json" in the sandbox
Then "src/app.py" of both places, ".env.example" and "personas.json" are readable under both rules, and every other file is refused under both rules

Scenario: [RVI-HP-09] [Tier C - Integration] the checks see the secret files and the reviewer does not
Given an epic whose "Integration results:" command writes the names that it finds of "secureFiles/key.jks" and "local.properties" to a file outside the copy, a main checkout with both files, and a stub reviewer for each of the four providers that lists the files of its working folder
When "run_external_review.py run --epic-dir demo --base main" runs once for each provider
Then the command has found both files each time, no list of a reviewer contains one of them, each run records a verdict, and the main checkout still holds both files

Scenario: [RVI-HP-10] [Tier C - Integration] a printed read-only command for Kiro starts the sandbox
Given a personal configuration that binds "ai_architect_reviewer" to "kiro-sol", and one that binds it to "claude-opus"
When "dev_config.py resolve ai_architect_reviewer --format argv" runs with "--mode read-only" and with "--mode write", and "resume_context.py --emit-prompt brief --brief-role task-reviewer --epic demo" runs, with each configuration
Then the read-only command for Kiro starts with "python3 <kit>/scripts/reviewer_sandbox.py -- kiro-cli chat", both in the answer and in the brief, and the other commands do not contain "reviewer_sandbox"

Scenario: [RVI-HP-11] [Tier C - Integration] the texts name the new commands and reasons where an agent needs them
Given the files "skills/finishing-a-development-branch/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/quality_check/references/gate4-speed-guide.md", "skills/cross-model-review/SKILL.md", "skills/principal-review/SKILL.md" and "skills/dev-config/SKILL.md"
When the test reads them
Then the first names "archive-done --epic-dir <epic_dir>" and "restore-ledgers"; the second and the third name "archive-done --epic-dir <epic_dir>"; the fourth names "IN_USE_PROTECTED" and "--quiet-hours"; the fifth and the sixth name "sandbox unavailable"; and the seventh names "kiro-sol" and "model not offered"

Scenario: [RVI-HP-12] [Tier C - Integration] one epic is reviewed in the sandbox and lands beside another epic
Given the epic "demo" with a finished task and the finished epic "other" in one repository, a foreign row of "other" in ".devtool/GATE_LEDGER.md" of the main checkout, the file "secureFiles/key.jks" in the worktree of "demo", and a stub "kiro-cli" that tries to write to the main checkout and then gives a passing verdict
When a review of "demo" runs with the provider "kiro", "archive-done --epic-dir demo" and a commit follow, and "land" runs
Then the record of the review has the lines "- **Sandbox**: sandbox-exec" and "- **Secrets**: 1 removed by name; not searched: files and output of the checks", the main checkout has no new file, the task of "other" is still in ".devtool/features/done/", the landing exits 0, and the foreign row is the only uncommitted change
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [RVI-EC-01] [Tier C - Integration] the refresh-session tests pass on a host without profiles
Given an empty temporary home
When "skills/refresh-session/resources/scripts/test_refresh_session.py" runs in a process of its own
Then it exits 0 with "Ran 48 tests" and "OK", and the temporary home is still empty

Scenario: [RVI-EC-02] [Tier C - Integration] only the exact path of a worktree matches
Given the folders ".worktrees/epic", ".worktrees/epic-slot-1", ".worktrees/my job" and ".worktrees/dự án" of a repository, a link to the repository, and one process each that works in "epic-slot-1", in "my job" through the link, and in "dự án"
When "in_use" asks about each of the four folders
Then "epic" gives None, and each of the others gives "in use by" with the number of its own process

Scenario: [RVI-EC-03] [Tier C - Integration] a caller is not taken for a user because it names the worktree
Given a Python process that asks "in_use" about the worktree whose absolute path is one of its own arguments
When it runs in the repository, and again in the worktree
Then the first answer is None, and the second is "in use by" with its own process number

Scenario: [RVI-EC-04] [Tier C - Integration] only a marker that proves a dead owner makes a folder a dead review copy
Given a folder "e-review-<pid>" of an ended process with these markers: complete; without "owner_started"; "kind" equal to "other"; the number of another ended process; "not json"; a link to a complete marker; and a folder "e-review-<pid>" of a running process with the right start time, with another start time, and with a start time that cannot be read
When "is_dead_review_copy" judges each folder
Then it returns True for the complete marker, for the one without "owner_started" and for the running process with another start time, and False for the others; and the review start and "worktree-gc" both call this function

Scenario: [RVI-EC-05] [Tier C - Integration] a stale pid file does not point at another program
Given a pid file with the number of a running program that does not listen on the port, and nobody who listens there
When "get_server_pid" and "stop_server" run for that port
Then the first returns None, the second returns False, and the program still runs and got no signal

Scenario: [RVI-EC-06] [Tier C - Integration] a review does not replace a folder that is not its own
Given a repository whose folder ".worktrees/demo-review-<pid of the test>" exists without a marker and holds "notes.txt"
When "review_worktree" starts for the name "demo"
Then it raises "ProofBlocked" with a text that names the folder and ends with "exists and is not a review copy", and "notes.txt" still holds its text

Scenario: [RVI-EC-07] [Tier C - Integration] archive-done archives the epic it is called for
Given the epics "alpha" and "beta", which both have all tasks in ".devtool/features/done/", in a new repository for each of five calls
When "sync_task_status.py archive-done" runs on the branch "epic/alpha", on "main", on "main" with "--epic-dir beta", on "main" with "--all", and on "main" after the tasks of "beta" are removed
Then the first archives "alpha" only; the second exits 1, archives nothing and prints "error: 2 epics are finished: alpha, beta. Name one with --epic-dir, or pass --all." on stderr; the third archives "beta" only; the fourth archives both; and the fifth archives "alpha"

Scenario: [RVI-EC-08] [Tier C - Integration] Kiro is ready only when it offers the bound model
Given a Kiro quota with 500 credits, the bound model "gpt-5.6-sol", and three lists of offered models: one with it, one without it, and none because the command failed
When "evaluate_provider_quota" of the review runner and "dev_config.py quota-check" judge each case
Then both accept the first and the third, and both refuse the second with "model not offered: gpt-5.6-sol"

Scenario: [RVI-EC-09] [Tier C - Integration] Claude starts only with a login that outlasts the review
Given a time limit of 1800 seconds and a stored login that ends in 2 hours, one that ends in 10 minutes and can be renewed, one that ends in 10 minutes and cannot be renewed, and no stored login
When "claude_login_outlasts" judges each case
Then the answers are True, True, False and True, the second case has stored the renewed login, and the review runner skips Claude in the third case with "login ends during the review and could not be renewed"

Scenario: [RVI-EC-10] [Tier C - Integration] variables with a secret do not reach the CLI
Given an environment with "HOME", "MY_TOKEN", "db_password", "GH_PAT", "APP_DATABASE_URL", "SSH_AUTH_SOCK", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "KIRO_API_KEY", "TOKENIZERS" and "PATHX"
When "clean_environment" filters it for "claude" and for "kiro"
Then both results keep "HOME", "TOKENIZERS" and "PATHX"; the first also keeps "ANTHROPIC_API_KEY" and "CLAUDE_CODE_OAUTH_TOKEN", the second also keeps "KIRO_API_KEY", and neither keeps another name

Scenario: [RVI-EC-11] [Tier C - Integration] the strip removes untracked secrets and nothing else
Given a review copy with the untracked files "app/key.properties", "ios/Release.xcconfig", ".env" and ".env.example", the untracked folder "secureFiles", the tracked file "config/google-services.json", and an untracked link "local.properties" to a file outside the copy
When "remove_secrets" runs
Then it returns 5, "app/key.properties", "ios/Release.xcconfig", ".env", "secureFiles" and the link are gone, and ".env.example", the tracked file and the target of the link are unchanged

Scenario: [RVI-EC-12] [Tier C - Integration] the record names the places that the strip did not search
Given an epic whose "Integration results:" command copies "secureFiles/key.jks" to "target/copied.jks.txt", and a main checkout with that key and the cache "target"
When a review runs with a stub reviewer
Then the line "- **Secrets**:" of the record is "1 removed by name; not searched: target, files and output of the checks", and neither the name "key.jks" nor its content stands in the record

Scenario: [RVI-EC-13] [Tier C - Integration] a here document never leaves the places of the reviewer
Given a stub "kiro-cli" that gives a here document with the text "42" to "/bin/cat" from "/bin/sh", from "/bin/bash" and from "/bin/zsh"
When it runs in the sandbox with a review copy as its working folder and then without a review copy in the main checkout, and each time tries to create the files "/private/tmp/rvi-<pid>", "/private/var/tmp/rvi-<pid>" and "/private/var/tmp/sh-thd-rvi-<pid>"
Then all three shells print "42" in the copy, in the main checkout "/bin/zsh" prints "42" and the other two print "cannot create temp file for here document", and all three files are refused both times
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [RVI-ST-01] [Tier C - Integration] the dashboard tests do not depend on the agent pool of the host
Given two outer homes, one empty and one whose ".d3nexus" describes a pool that is "exhausted"
When "tests/test_fpg_dashboard_sync.py" and "tests/test_tdp_pool_quota_sync.py" run with each home
Then the four runs exit 0 and report the same number of passed tests for each file

Scenario: [RVI-ST-02] [Tier C - Integration] a process that starts after the listing protects its worktree
Given two merged, clean worktrees whose entries "worktree-gc" has already classified as "MERGED_CLEAN", and stand-ins for "lsof", "ps" and "git" that write each call to one log and then start the real program
When a process starts to work in the first one and "apply_removals" runs with both entries
Then the folder and the branch of the first are still there, and the actions of its entry are "skipped:changed_since_classification"; the second is gone, and in the log the two calls right before its "git worktree remove" are "lsof" and "ps"

Scenario: [RVI-ST-03] [Tier C - Integration] a merged worktree is removed only after a quiet period
Given three repositories with a merged, clean worktree whose HEAD moved 1 hour ago, 7 hours ago and 1 hour ago
When "worktree-gc --apply" runs in the first two, and "worktree-gc --apply --quiet-hours 0" in the third
Then the first worktree stays with the bucket "IN_USE_PROTECTED" and the reason "HEAD moved 60 min ago", and the other two are removed

Scenario: [RVI-ST-04] [Tier C - Integration] a server that ignores the polite signal is ended, and a taken-over port is not touched
Given the quota server in a version that ignores SIGTERM, a version that ends on SIGTERM while another program takes over the port at once, a version that ends by itself during the protection check while another program takes over the port, and a version that ignores SIGTERM and whose process number belongs to a newer quota server from the protection check on, or from the first signal on
When "stop_server" runs for each
Then the first server has ended and the answer is True; in the next two cases the answer is True, the other program still runs and got no signal, and in the third "stop_server" sent no signal at all; and in the last two the newer quota server still runs, and after the change of the process it got no signal

Scenario: [RVI-ST-05] [Tier C - Integration] a killed review always leaves a copy that the next review removes
Given a main checkout with "secureFiles/key.jks", and a process that creates a review copy with caches and is killed right after "git worktree add", right after the marker, right after the caches, and in the middle of the removal
When "review_worktree" starts and ends after each kill
Then after each of the last three kills the copy of the killed process is gone; and after the first kill the folder stays and holds no file from "secureFiles"

Scenario: [RVI-ST-06] [Tier C - Integration] a row that another program adds during a landing is kept
Given a main checkout with a foreign row, and a hook of the repository that appends another row to the same ledger while the merge runs
When "land" runs
Then it exits 0, and the ledger holds the rows of the branch, the foreign row and the new row exactly once each

Scenario: [RVI-ST-07] [Tier C - Integration] a killed landing loses no ledger row
Given a main checkout with a foreign row, and a landing that is killed after the rows are set aside, after the merge, and after the rows are back but before the set-aside is deleted
When "land" runs again after each kill, and then "restore-ledgers --base main"
Then "land" exits 3 each time with "run restore-ledgers --base main"; "restore-ledgers" exits 0 and leaves the set-aside folder empty; in the first case the ledger has the same SHA-256 as before the landing; and in the other two it holds all rows of the branch and the foreign row exactly once each

Scenario: [RVI-ST-08] [Tier C - Integration] a slot that is still used survives the landing and goes away later
Given a verified branch "epic/demo" and its merged, clean slot "epic/demo-slot-1", in whose worktree a process works
When "land" runs, the process ends, and the pool cleanup runs
Then the landing exits 0 and lists "epic/demo-slot-1: in use by <pid> (<program>)" under "preserved_in_use" of its "pool_cleanup", the folder and the branch are still there, and after the cleanup both are gone

Scenario: [RVI-ST-09] [Tier C - Integration] Kiro is asked for its models once per run
Given a stub "kiro-cli" that counts how often it is called with "--list-models", and a configuration that binds all three roles to "kiro-sol"
When "dev_config.py quota-check" runs once
Then its output names all three roles with "kiro/kiro-sol", and the counter is 1

Scenario: [RVI-ST-10] [Tier C - Integration] the private folder of a sandboxed run does not outlive it
Given a stub CLI that writes to "$TMPDIR" and then ends with 0, ends with 3, or runs until its time limit is over
When each runs in the sandbox
Then the stub could write each time, "$TMPDIR" had a name that starts with "d3nexus-review-", and no such folder is left afterwards

Scenario: [RVI-ST-11] [Tier C - Integration] the record tells how each reviewer was limited
Given a stub reviewer for each of the four providers, "ANTHROPIC_API_KEY" set for the run of Claude, and an old record without the two lines
When a principal review, which copies no caches, runs with each provider, and "run_external_review.py check" reads the old record
Then the line "- **Sandbox**:" is "sandbox-exec" for Kiro, "sandbox-exec; open: login keychain, ANTHROPIC_API_KEY" for Claude and "provider limits" for Codex and Antigravity; the line "- **Secrets**:" is "none copied" in all four records; and the check gives the same result for the old record as before

Scenario: [RVI-ST-12] [Tier C - Integration] every new suite is part of the verification of the kit
Given the files "tests/test_rvi_*.py", "scripts/verify.sh" and "CHANGELOG.md"
When the test compares them
Then "SUITES" has one entry of the section "67" for each of these files and none for a missing file, and the unreleased part of the change log names "reviewer_sandbox", "restore-ledgers", "--quiet-hours" and "kiro-sol"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [RVI-AR-01] [Tier C - Integration] no script of the kit goes around the guard
Given all tracked Python and shell files below "scripts/", "skills/" and "bin/", without test files
When the test searches them for "/usr/bin/security"
Then no file contains it

Scenario: [RVI-AR-02] [Tier C - Integration] the pool cleanup asks for the slot before it removes it
Given a merged, clean slot in four situations: its write lock is held by another process, a process works in it, the same with "--discard-unmerged", and nobody uses it; and stand-ins for "lsof", "ps" and "git" that write each call to one log and then start the real program
When the pool cleanup runs in each situation
Then the first three exit with a code other than 0, keep the folder and the branch, and print "Preserved slot(s) in use: epic/demo-slot-1: " followed by "another write-mode dispatch holds this checkout" in the first and by "in use by <pid> (<program>)" in the other two; and the fourth exits 0, removes both and prints no such line, and in its log the two calls right before "git worktree remove" are "lsof" and "ps"

Scenario: [RVI-AR-03] [Tier C - Integration] a protected process is never stopped
Given the quota server on the port, and a protection check that names its process
When "stop_server" runs
Then it returns False, prints the process number with "không dừng", and the server still runs

Scenario: [RVI-AR-04] [Tier C - Integration] a rejected merge leaves the ledgers byte for byte
Given a main checkout with foreign rows in both ledgers, and a "commit-msg" hook that rejects the merge
When "land" runs
Then it exits 1, HEAD of "main" has not moved, both ledgers have the same SHA-256 as before, and the set-aside folder is empty

Scenario: [RVI-AR-05] [Tier C - Integration] a sandboxed CLI writes only where the rules allow it
Given the review copy, its main checkout, and a temporary home with ".kiro/settings/mcp.json", ".kiro/agents/", ".claude/settings.json", ".claude/hooks/" and ".claude/plugins/"
When the stub of each CLI writes to the copy, to "$TMPDIR", to the main checkout, to ".git" of the main checkout, to the home, to the marker, to ".git" of the copy, and to its own settings, hooks, agents and plugins, removes the marker and renames the copy
Then writing to the copy, to "$TMPDIR" and to the session folder of its own CLI works, and everything else is refused

Scenario: [RVI-AR-06] [Tier C - Integration] a sandboxed CLI cannot hand work to a program outside
Given an application folder with a stub program that writes a file outside the copy, and a running listener on a socket named "docker.sock" and on one named "agent.1" in a folder "ssh-x"
When the stub of each CLI runs "/usr/bin/open -g -n" for the application, connects to both sockets, and starts "/usr/bin/ssh -V", "/usr/bin/osascript -e 1", "/bin/launchctl version" and "gh --version"
Then all of them are refused, the file of the application does not exist, and "/usr/bin/security help" is refused under Kiro's rules and works under Claude's rules

Scenario: [RVI-AR-07] [Tier C - Integration] Claude sees one keychain file and cannot change it
Given a temporary home with "Library/Keychains/login.keychain-db" and "Library/Keychains/other.keychain-db", which are plain text files
When the stub "claude" reads both and writes to both and to a new file beside them, and the stub "kiro-cli" reads the first
Then only the first read succeeds

Scenario: [RVI-AR-08] [Tier C - Integration] the limits hold for the children of a CLI and end at the sandbox
Given a process outside the sandbox
When a stub CLI sends a signal to it, sends a signal to a child of its own, and starts a shell that starts a Python program that writes to the main checkout
Then the first is refused and the process still runs, the second works, and the third is refused

Scenario: [RVI-AR-09] [Tier C - Integration] the dispatchers put exactly the read-only runs of Kiro into the sandbox
Given a stub for each of "kiro-cli", "claude" and "codex" that writes a file to its working folder, the direct dispatcher and the direct dispatch of the lifecycle runner
When both dispatch each stub with the mode "read-only" and with the mode "write"
Then the file is missing after the two read-only runs of Kiro and exists after all other runs

Scenario: [RVI-AR-10] [Tier C - Integration] the review runner puts every run of Kiro and Claude into the sandbox
Given a stub reviewer for each of the four providers that tries to write to the main checkout, and a principal review and a code review for each
When the eight reviews run
Then the main checkout has the files of the Codex and Antigravity stubs only, and all eight reviews record a verdict

Scenario: [RVI-AR-11] [Tier C - Integration] the reviewer instructions explain the sandbox and the texts keep their limits
Given the two instruction files "skills/dev-implementation/references/external-review-prompt.md" and "skills/principal-review/references/principal-review-prompt.md", and the size limits of the kit
When the test reads and counts them
Then each of the two contains "Operation not permitted" and "is not a finding"; "skills/dev-implementation/SKILL.md" has at most 4470 words, "skills/dev-lifecycle/SKILL.md" at most 2495, and "rules/CRITICAL_RULES.md" at most 8192 bytes

Scenario: [RVI-AR-12] [Tier C - Integration] the rules protect the real home also for a caller in the home of an agent profile
Given a temporary home with ".ssh/id" and the profile home "antigravity_homes/p", and a caller whose "HOME" is the profile home and who has no "REAL_HOME"
When a stub "kiro-cli" prints its "HOME" and reads ".ssh/id" of the temporary home in the sandbox
Then it prints the path of the temporary home, and the reading is refused

Scenario: [RVI-AR-13] [Tier C - Integration] a sandboxed CLI cannot read the environment of a program outside
Given a running Python program outside the sandbox that has "MY_TOKEN" with the value "hunter2" in its environment
When a stub CLI asks the kernel for the arguments and the environment of that program with "sysctl", and asks for those of a child of its own
Then the first is refused, the second works, "hunter2" stands nowhere in the output, and "/bin/ps" cannot start
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [RVI-FR-01] [Tier C - Integration] a pytest test that calls the keychain tool fails
Given a copy of "tests/conftest.py" and "tests/host_guard/" in a temporary folder with one test that calls "security find-generic-password -w secret-value" and ignores the result, and one that replaces the file functions of Python and calls nothing
When pytest runs in that folder
Then the first test is reported as an error with "the test called the keychain tool of the host: security find-generic-password", the second passes, and "secret-value" stands nowhere in the output

Scenario: [RVI-FR-02] [Tier C - Integration] a unittest suite that calls the keychain tool fails in verify.sh
Given the function "run_suite" of "scripts/verify.sh" and a "unittest" file that calls "security find-generic-password", ignores the result and passes
When "run_suite" runs that file
Then the suite counts as failed, and its output contains "the suite called the keychain tool of the host"

Scenario: [RVI-FR-03] [Tier C - Integration] a worktree stays when the system gives no usable answer
Given a stub "lsof" that prints a list without the asking process and exits 0, prints nothing and exits 1, prints a list and exits 1, or runs longer than the limit; a "PATH" without "lsof"; and a stub "ps" that exits 1
When "worktree-gc --apply --quiet-hours 0" runs on a merged, clean worktree in each case
Then the worktree stays with the bucket "IN_USE_PROTECTED" and a reason that starts with "cannot check: ", and each stub was called twice

Scenario: [RVI-FR-04] [Tier C - Integration] the server is not stopped when nobody can say who listens
Given a stub "lsof" that prints nothing and exits 1, a "PATH" without "lsof", and a stub "lsof" that runs longer than the limit, each beside a running quota server
When "stop_server" runs in each case
Then the first prints that the server does not run, the other two print "không dừng gì", all three return False, and the server still runs

Scenario: [RVI-FR-05] [Tier C - Integration] cancelling an epic in the dashboard keeps a worktree in use
Given an epic with a clean worktree in which a process works
When the dashboard cancels the epic with "remove_worktree", and does it again after the process has ended
Then the first answer has an entry with the path of the worktree and "in use by <pid> (<program>)" under "skipped_in_use" of "worktree_cleanup", and the folder is there; the second answer has it under "removed", and the folder is gone

Scenario: [RVI-FR-06] [Tier C - Integration] a failed check after the merge puts everything back
Given a main checkout with foreign rows in both ledgers, and a check of the merged tree that is made to fail
When "land" runs
Then it exits 4, "main" points to its old commit, and both ledgers have the same SHA-256 as before

Scenario: [RVI-FR-07] [Tier C - Integration] land changes nothing when a condition for the ledger rows is broken
Given a main checkout in twelve situations: a committed row is changed, a committed row is deleted, a change is staged, the ledger is a link, the ledger has CR line ends, a byte order mark, invalid UTF-8, a NUL byte or no final line break, another file collides as well, a set-aside is left over, and another process holds ".devtool/.memory.lock"
When "land" runs in each situation
Then it exits 3 each time, "main" has not moved, every file of the main checkout is unchanged, and the message names the condition: "was changed, moved or deleted" for the first two, "has staged changes", "is not a regular file", "has CR line ends", "starts with a byte order mark", "is not UTF-8", "contains a NUL byte", "has no final line break", "is not a ledger", "run restore-ledgers" and "another command holds .devtool/.memory.lock"

Scenario: [RVI-FR-08] [Tier C - Integration] rows that cannot be put back are reported and kept
Given a main checkout with a foreign row, and a ledger that a hook damages with a NUL byte while the merge runs
When "land" runs
Then it exits 0, a warning names the folder of the set-aside and "run restore-ledgers", and the folder holds the original bytes of the ledger

Scenario: [RVI-FR-09] [Tier C - Integration] a model that Kiro does not know is a provider problem
Given the error texts "InvalidModelError: no such model", "Error: model gpt-5.6-sol is not available on your plan" and "sandbox unavailable: sandbox-exec is missing", and the test output "AssertionError: item is not available"
When "classify_dispatch_failure" judges each with exit code 1
Then the first three are "model_unavailable", and the last is "task_failure"

Scenario: [RVI-FR-10] [Tier C - Integration] a read-only run of Kiro does not start without the sandbox
Given a host whose sandbox cannot start, because "sandbox-exec" is missing and because the caller is already in a sandbox
When the direct dispatcher and the lifecycle runner dispatch a stub "kiro-cli" with the mode "read-only"
Then each dispatch ends as "model_unavailable", its report contains "sandbox unavailable", the stub has not started, and no option in the help of "dev_config.py dispatch" and of "reviewer_sandbox.py" has "sandbox" or "unsafe" in its name

Scenario: [RVI-FR-11] [Tier C - Integration] a read-only run of Kiro cannot write to the project
Given a stub "kiro-cli" that writes to its working folder, reads "src/app.py" and ".env" there, and prints both results
When the direct dispatcher starts it with the mode "read-only"
Then the working folder is unchanged, the output shows the content of "src/app.py", and it does not show the content of ".env"

Scenario: [RVI-FR-12] [Tier C - Integration] no reviewer starts while a secret file is still in the copy
Given a main checkout with "secureFiles/key.jks", and a check that takes the write permission of the folder "secureFiles" in the review copy away
When a review runs with a stub reviewer that writes a file when it starts
Then the runner exits 2, prints "Secret files" and "a listed file could not be removed from the review copy" without the name "key.jks", the file of the reviewer does not exist, no round is recorded, and the review copy is gone

Scenario: [RVI-FR-13] [Tier C - Integration] the next provider is asked when the sandbox is not available
Given the provider order "kiro", "claude", "codex", a host whose sandbox cannot start, and a stub reviewer for each
When "run_external_review.py run --auto-quota" runs, and then again with the order "kiro", "claude"
Then the first review is recorded for Codex and lists "kiro/default: SKIPPED (sandbox unavailable" and "claude/default: SKIPPED (sandbox unavailable" as skipped, the second exits 3, and the stubs of Kiro and Claude have not started

Scenario: [RVI-FR-14] [Tier C - Integration] no text keeps an instruction that the epic made wrong
Given all tracked English texts below "skills/", "rules/" and "docs/", without reports, epics and plans
When the test searches them
Then none calls "archive-done" without "--epic-dir" or "--all", and none contains "merge/copy those rows onto the branch"

Scenario: [RVI-FR-15] [Tier C - Integration] a missing Kiro program is reported by its name
Given a "PATH" without "kiro-cli", and a host whose sandbox can start
When the direct dispatcher and the lifecycle runner dispatch Kiro with the mode "read-only"
Then both runs are "model_unavailable", and the error text of each is "CLI binary 'kiro-cli' not found on PATH"
```

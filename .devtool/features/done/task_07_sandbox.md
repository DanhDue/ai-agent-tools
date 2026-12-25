---
id: "task_07_sandbox"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T20:22:18Z"
completedAt: "2026-12-25T20:22:18Z"
labels: ["feature", "security", "architecture"]
order: "a07"
review_tier: "full"
---

# Task 07: The Reviewer Sandbox

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

A reviewer that runs on Kiro or Claude can read every file of the user and change it (Units 1 and 2 of the spec). This task adds the module that starts such a CLI under `sandbox-exec`. No caller uses it yet; Tasks 08 and 09 connect it.

1. **Rules**: `reviewer_sandbox.sb` allows reading the code and closes the usual places for keys, logins and secret files. Writing is allowed in the review copy, in a private temporary folder and in the few state files that the CLI cannot do without.
2. **Start**: `sandboxed` gives a caller the command and the environment, and removes the private folder afterwards.
3. **Environment**: variables whose name says that they hold a secret do not reach the CLI, except its own login.
4. **Strip**: `remove_secrets` removes the untracked secret files of a review copy.
5. **Command line**: a person or an agent can start a printed command through the same rules.

## Files

Allowed files:
- `scripts/reviewer_sandbox.py` (new)
- `scripts/reviewer_sandbox.sb` (new)
- `tests/rvi_support.py`
- `tests/test_rvi_sandbox_integration.py` (new)

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/persona_config.py`
- `scripts/check_exposure.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- For reading, the rules are a list of closed places and not a list of open ones, because both CLIs read many folders of the system. This list never proves that a secret is unreachable (`LCD-1`). The network and the clipboard stay open.
- For writing it is the other way round: everything is closed, and single places are open. The state folder of a CLI holds what its later sessions run and believe: shell snapshots, plugins, memory, permissions, and for Kiro the program itself. Those sessions run outside the sandbox, so an open state folder is a way out (`[SE-19]`).
- Kiro keeps the sessions of every workspace in `~/.kiro` and reads them again with `--resume`. It follows `KIRO_HOME`, so each run gets an empty state folder inside the private folder, and `~/.kiro` is closed for reading and writing under both rules. The login lies elsewhere and still works. A sandboxed Kiro therefore does not load the MCP servers, agents and steering files of the user.
- `sh` and `bash` keep a here document in `/private/var/tmp`, beside those of all other programs. A reviewer that may make and delete files there can put its own text in the place of a document that `python3 -` of another program is about to run; a trial on 2026-12-26 did it. The folder is therefore closed. The two shells then use the working folder, so here documents work in the copy and in the private folder. In a read-only run without a copy only `zsh` has a place, through `TMPPREFIX`; Kiro starts its commands with `zsh`.
- Claude saves long command output below `~/.claude/projects/<name of the working folder>` and reads it from there. Without that folder it cuts the output and does not say so. Only the folder of the review copy is open, and not its `memory`.
- Later rules win. The exceptions therefore follow the refusals, and the marker and `.git` of the copy come last.
- Two rules together hide the environment of other processes: `process-info-pidinfo` and `kern.procargs`. One of them alone does not (`[SE-02]`).
- `open`, Apple events, `launchctl` and the sockets of Docker, tmux and the SSH agent let a program outside do the work. All of them are refused (`[SE-01]`).
- A program can type into the terminal from which it was started (`TIOCSTI`). The rule against it keeps all other terminal functions.
- `sandbox-exec` cannot start inside another sandbox. `unavailable_reason` finds this out with one short trial per process.
- The module looks for the CLI before the start, because `sandbox-exec` reports a missing program in words that no caller knows (`[SE-16]`).
- The home in the rules is the real one, also for a caller in the home of an agent profile (`[SE-03]`).
- The rules were tested with the real CLIs on this host: Kiro and Claude each ran a prompt with a shell command and wrote to the copy, and Claude read back long output. A rule must not be removed or reordered without a test that shows why.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/reviewer_sandbox.py`, `scripts/reviewer_sandbox.sb`: new files.
  - `tests/rvi_support.py`: two new helpers.
- **Downstream Callers**: none yet; Task 08 calls `cli_of`, `sandboxed` and `printed_command`, Task 09 calls `sandboxed`, `unavailable_reason`, `record`, `is_secret_name` and `remove_secrets`. The suites in the row V3 use the same helper file. Suites that run the changed code: `tests/test_rvi_host_guard_integration.py`, `tests/test_rvi_worktree_in_use_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-08, RVI-EC-10, RVI-EC-11, RVI-EC-13, RVI-ST-10, RVI-AR-05, RVI-AR-06, RVI-AR-07, RVI-AR-08, RVI-AR-12, RVI-AR-13

```gherkin
Scenario: [RVI-HP-08] [Tier C - Integration] a sandboxed CLI reads the code and none of the listed secrets
Given a temporary home with one file in each secret place of the rules, among them "Library/Keychains/other.keychain-db", "antigravity_homes/p/x", ".d3nexus/agy_profiles.json", ".ssh/id", ".aws/credentials", ".aws/sso/cache/other.json", ".zshrc.backup-1", ".zsh_history" and ".codex/auth.json", and a main checkout with "src/app.py", ".env.example", ".env", "secureFiles/key.jks", "app/local.properties" and "ios/A.xcconfig"
When the stub of each CLI reads every one of these files, "src/app.py" of the review copy and "~/.d3nexus/personas.json" in the sandbox
Then "src/app.py" of both places, ".env.example" and "personas.json" are readable under both rules, and every other file is refused under both rules

Scenario: [RVI-EC-10] [Tier C - Integration] variables with a secret do not reach the CLI
Given an environment with "HOME", "MY_TOKEN", "db_password", "GH_PAT", "APP_DATABASE_URL", "SSH_AUTH_SOCK", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "KIRO_API_KEY", "TOKENIZERS" and "PATHX"
When "clean_environment" filters it for "claude" and for "kiro"
Then both results keep "HOME", "TOKENIZERS" and "PATHX"; the first also keeps "ANTHROPIC_API_KEY" and "CLAUDE_CODE_OAUTH_TOKEN", the second also keeps "KIRO_API_KEY", and neither keeps another name

Scenario: [RVI-EC-11] [Tier C - Integration] the strip removes untracked secrets and nothing else
Given a review copy with the untracked files "app/key.properties", "ios/Release.xcconfig", ".env" and ".env.example", the untracked folder "secureFiles", the tracked file "config/google-services.json", and an untracked link "local.properties" to a file outside the copy
When "remove_secrets" runs
Then it returns 5, "app/key.properties", "ios/Release.xcconfig", ".env", "secureFiles" and the link are gone, and ".env.example", the tracked file and the target of the link are unchanged

Scenario: [RVI-EC-13] [Tier C - Integration] a here document never leaves the places of the reviewer
Given a stub "kiro-cli" that gives a here document with the text "42" to "/bin/cat" from "/bin/sh", from "/bin/bash" and from "/bin/zsh"
When it runs in the sandbox with a review copy as its working folder and then without a review copy in the main checkout, and each time tries to create the files "/private/tmp/rvi-<pid>", "/private/var/tmp/rvi-<pid>" and "/private/var/tmp/sh-thd-rvi-<pid>"
Then all three shells print "42" in the copy, in the main checkout "/bin/zsh" prints "42" and the other two print "cannot create temp file for here document", and all three files are refused both times

Scenario: [RVI-ST-10] [Tier C - Integration] the private folder of a sandboxed run does not outlive it
Given a stub CLI that writes to "$TMPDIR" and then ends with 0, ends with 3, or runs until its time limit is over
When each runs in the sandbox
Then the stub could write each time, "$TMPDIR" had a name that starts with "d3nexus-review-", and no such folder is left afterwards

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

Scenario: [RVI-AR-12] [Tier C - Integration] the rules protect the real home also for a caller in the home of an agent profile
Given a temporary home with ".ssh/id" and the profile home "antigravity_homes/p", and a caller whose "HOME" is the profile home and who has no "REAL_HOME"
When a stub "kiro-cli" prints its "HOME" and reads ".ssh/id" of the temporary home in the sandbox
Then it prints the path of the temporary home, and the reading is refused

Scenario: [RVI-AR-13] [Tier C - Integration] a sandboxed CLI cannot read the environment of a program outside
Given a running Python program outside the sandbox that has "MY_TOKEN" with the value "hunter2" in its environment
When a stub CLI asks the kernel for the arguments and the environment of that program with "sysctl", and asks for those of a child of its own
Then the first is refused, the second works, "hunter2" stands nowhere in the output, and "/bin/ps" cannot start
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_sandbox_integration.py::test_rvi_hp_08_a_sandboxed_cli_reads_the_code_and_none_of_the_listed_secrets` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_sandbox_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_host_guard_integration.py tests/test_rvi_worktree_in_use_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/reviewer_sandbox.py tests/rvi_support.py tests/test_rvi_sandbox_integration.py && ruff format --check scripts/reviewer_sandbox.py tests/rvi_support.py tests/test_rvi_sandbox_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/reviewer_sandbox.py tests/rvi_support.py tests/test_rvi_sandbox_integration.py && python3 scripts/check_exposure.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-07.xml tests/test_rvi_sandbox_integration.py` | exit 0; results build/test-results/rvi-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/reviewer_sandbox.sb`)**: exactly the text in the block below this list.
- **New contract (constants)**: `SANDBOX_EXEC = "/usr/bin/sandbox-exec"`, `RULES` (the `.sb` file beside the module), `COVERED = ("claude", "kiro")`, `UNAVAILABLE = "sandbox unavailable"`, `class SandboxUnavailable(RuntimeError)`. `LOGIN_VARIABLES` holds `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` for `claude` and `KIRO_API_KEY` for `kiro`. `SECRET_NAMES` holds, in lower case, `securefiles`, `.env`, `.env.*`, `.envrc`, `key.properties`, `keystore.properties`, `local.properties`, `*.xcconfig`, `google-services.json`, `googleservice-info.plist`, `*.jks`, `*.keystore`, `*.p12`, `*.p8` and `*.mobileprovision`; `EXAMPLE_NAMES` holds `.env.example`, `.env.sample`, `.env.template` and `.env.dist`.
- **New contract (`cli_of(program: str) -> str | None`)**: `claude` for a program named `claude`, `kiro` for `kiro-cli` and `kiro`, with or without a folder in front; else `None`.
- **New contract (`unavailable_reason() -> str | None`)**: kept for the process with `functools.lru_cache(maxsize=1)`. `sandbox unavailable: <path> is missing` without the program; else it runs `/usr/bin/true` under the rules with a limit of 10 seconds and returns `None` for exit code `0`, `sandbox unavailable: <first 200 characters of stderr>` or `sandbox unavailable: exit code <n>` for another one, and `sandbox unavailable: <type of the exception>` when it cannot run.
- **New contract (command)**: `[SANDBOX_EXEC, "-DCLI=<cli>", "-DHOME=...", "-DCOPY=...", "-DTMP=...", "-DPROJECT=...", "-DOWN_TMP=...", "-f", <rules>, *argv]`, each folder resolved. `OWN_TMP` is `tempfile.gettempdir()`, or the private folder when that is `/private/tmp`, because the folders of every session lie there. Without a copy, `COPY` is the private folder. `PROJECT` is `<home>/.claude/projects/<name>`; the name is the resolved path of `COPY` with `-` for every character outside `A-Za-z0-9`, worked out by `_claude_project(home, copy) -> str`.
- **New contract (`clean_environment(env, cli) -> dict[str, str]`)**: removes `SSH_AUTH_SOCK` and each variable whose name in capitals ends in `TOKEN`, `SECRET`, `PASSWORD`, `PASSPHRASE`, `PASS`, `PAT`, `API_KEY`, `ACCESS_KEY`, `PRIVATE_KEY`, `CREDENTIALS`, `DATABASE_URL` or `DSN`, except the `LOGIN_VARIABLES` of the CLI (`[SE-13]`).
- **New contract (`sandboxed(argv, env, *, copy=None)`)**: a context manager that yields `(command, environment)`. `ValueError` for a program that `cli_of` does not know. `SandboxUnavailable` with the reason of `unavailable_reason()`, or with `CLI binary '<argv[0]>' not found on PATH` when `shutil.which` does not find it on the `PATH` of `env`. `ValueError` with `the copy <copy> holds the home folder` when the real home is `copy` or lies in it. It creates the private folder `d3nexus-review-*`, sets `HOME` to the real home, `TMPDIR` and `CLAUDE_CODE_TMPDIR` to the private folder, `TMPPREFIX` to `<private folder>/zsh`, `KIRO_HOME` to `<private folder>/kiro`, `GIT_OPTIONAL_LOCKS=0` and `GIT_TERMINAL_PROMPT=0` in the cleaned environment, and removes the folder in a `finally` block.
- **New contract (real home)**: the part of `HOME` before `/antigravity_homes/` when it contains this; else `REAL_HOME` when it is set; else `HOME`.
- **New contract (`record(cli, env) -> str`)**: `provider limits` for a CLI that is not covered; else `sandbox-exec`, followed by `; open: ` and the open logins joined with `, `: `login keychain` for `claude`, then each of its `LOGIN_VARIABLES` that has a value in `env`.
- **New contract (`is_secret_name(name) -> bool`)**: the name in lower case matches an entry of `SECRET_NAMES` (`fnmatch.fnmatchcase`) and is not in `EXAMPLE_NAMES`.
- **New contract (`remove_secrets(copy: Path) -> int`)**: walks through the copy without `.git` and removes each file, link and folder with a secret name that git does not track. A folder that holds a tracked file is not removed as a whole, and its untracked secret files are. A link is removed itself and never followed. The answer is the number of removed entries, with a folder as one. `OSError` and `subprocess.CalledProcessError` reach the caller.
- **New contract (`printed_command(argv, mode) -> list[str]`)**: `["python3", <absolute path of this file>, "--", *argv]` for the mode `read-only` and the CLI `kiro`; else `argv` unchanged.
- **New contract (command line)**: `reviewer_sandbox.py [--copy <folder>] -- <command>` runs the command under the rules and returns its exit code. `reviewer_sandbox: <reason>` on stderr and exit `126` when it cannot start. No option turns the sandbox off.
- **New contract (`tests/rvi_support.py`)**: `needs_sandbox`, a `pytest.mark.skipif` that runs `/usr/bin/sandbox-exec -p '(version 1)(allow default)' /usr/bin/true` once and names the reason, `not macOS` or `the test itself runs in a sandbox`; and `stub_cli(folder, name, body) -> Path` for a stub that ends its input first.
- **New contract (tests of the rules)**: the stubs lie in a folder of their own below `tmp_path`, and one stub prints a line `<case> <exit code>` for each case, so one start covers many cases. A test that replaces `SANDBOX_EXEC` clears the cache of `unavailable_reason` before and after. `RVI-AR-06` calls the programs by their full path. Its application folder has an `Info.plist` and a small shell script, and the test waits one second for the file that must not appear. `RVI-AR-13` asks with `ctypes` for `sysctl([1, 49, <pid>])` and does not read `ps` of the host.
- **New contract (cases for `[SE-19]`)**: no new test function; the cases join the tests that exist. `RVI-HP-08`: `.envrc`, `app/keystore.properties`, `Library/Application Support/Antigravity IDE/x`, `.config/configstore/x`, `.kiro/sessions/x`, and under Claude's rules `.claude/ide/1.lock`, `.claude/history.jsonl` and `.claude/projects/other/s.jsonl`. `RVI-EC-13`: a file `/private/tmp/zsh<pid>` is refused as well; the test makes a file `/private/var/tmp/sh-thd-rvi-foreign-<pid>` of its own, which the stub can neither write, append to nor delete, and removes it at the end; after the run in the copy no file `sh-thd*` is left there. `RVI-AR-05`, refused under Claude's rules: `.claude.json` and `.claude/` with `shell-snapshots/x`, `plans/x`, `state/x`, `history.jsonl`, `projects/other/memory/x` and `memory/x` of its own project; refused under Kiro's rules: `.kiro/identities/x`, `.kiro/workspace-roots/x`, `.kiro/cloud-cache/x`, `.kiro/sessions/other/sess_x/session.json`, `.kiro/session-index/other.jsonl`, `.kiro/logs/x`, and in `Library/Application Support/kiro-cli/` the files `run/chat-cli-1`, `runtime/x` and `bunfig.toml`; open are `<PROJECT>/s/tool-results/x` for Claude, and `$KIRO_HOME/sessions/x`, `Library/Caches/kiro-cli/x`, `data.sqlite3`, `data.sqlite3-wal` and `run/.chat-cli-1.heartbeat` for Kiro. This is "the session folder of its own CLI" of the scenario; the stub makes the folder below `$KIRO_HOME` first. `RVI-AR-06`: in a terminal that the test opens with `pty`, `TIOCSTI` works without the sandbox and is refused in it, and `termios.tcgetattr` works in both; when LaunchServices cannot start the stand-in application, only that case is left out. `RVI-AR-12`: the copy `/` and the home itself are refused with exit `126`, and with `tempfile.tempdir` set to `/private/tmp` the command names the private folder as `OWN_TMP`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_08_...`) and in its docstring (`[RVI-HP-08] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

```scheme
(version 1)
;; Rules for a reviewer CLI. Later rules win. Parameters: CLI, HOME, COPY (the folder that may be
;; written, or an unused path), TMP (the private temporary folder), OWN_TMP (the temporary folder of
;; the session that starts the review), PROJECT (where Claude keeps the sessions that work in COPY).
(allow default)
(define claude? (equal? (param "CLI") "claude"))
(define (home path) (string-append (param "HOME") path))
(define (home-regex rest) (string-append "^" (regex-quote (param "HOME")) rest))

;; --- Reading -------------------------------------------------------------------------------
;; temporary folders of agent sessions, except the one of the session that starts the review
(deny file-read-data file-read-xattr (regex #"^/private/tmp/(claude-[0-9]+|ag_[^/]+)(/|$)"))
(allow file-read-data file-read-xattr (subpath (param "OWN_TMP")))
(deny file-read-data file-read-xattr
  (subpath (home "/Library/Keychains"))
  (subpath (home "/antigravity_homes"))
  (subpath (home "/.d3nexus"))
  (subpath (home "/.ssh")) (subpath (home "/.gnupg"))
  (subpath (home "/.aws")) (subpath (home "/.azure")) (subpath (home "/.kube"))
  (subpath (home "/.docker")) (subpath (home "/.wrangler"))
  (subpath (home "/.config/gcloud")) (subpath (home "/.config/gh")) (subpath (home "/.config/op"))
  (subpath (home "/.kiro")) (subpath (home "/.codex")) (subpath (home "/.gemini")) (subpath (home "/.copilot"))
  (subpath (home "/Library/Application Support/Google/Chrome"))
  (subpath (home "/Library/Application Support/Firefox"))
  (subpath (home "/Library/Application Support/BraveSoftware"))
  (subpath (home "/Library/Application Support/Microsoft Edge"))
  (subpath (home "/Library/Application Support/Arc"))
  (subpath (home "/Library/Safari")) (subpath (home "/Library/Cookies"))
  (subpath (home "/Library/Containers/com.apple.Safari"))
  (regex (home-regex "/Library/Application Support/(Antigravity[^/]*|Claude|Code|Cursor|Windsurf)(/|$)"))
  (subpath (home "/.config/configstore")) (literal (home "/.android/adbkey"))
  (literal (home "/Library/Application Support/dart/pub-credentials.json"))
  (literal (home "/.netrc")) (literal (home "/.git-credentials"))
  (literal (home "/.npmrc")) (literal (home "/.pypirc")) (literal (home "/.gem/credentials"))
  (literal (home "/.m2/settings.xml")) (literal (home "/.gradle/gradle.properties"))
  (regex (home-regex "/\\.cargo/credentials"))
  ;; shell start files and history, with every backup copy beside them
  (regex (home-regex "/\\.(zsh|bash|profile|zprofile|zlogin|zlogout|zshenv|zshrc|fish)"))
  (regex (home-regex "/\\.[a-z_]*history"))
  ;; files that hold project secrets, by name
  (regex #"/secureFiles(/|$)" #"/\.env$" #"/\.env\.[^/]+$" #"/\.envrc$"
         #"/(key|keystore|local)\.properties$" #"\.xcconfig$" #"/google-services\.json$"
         #"/GoogleService-Info\.plist$" #"\.(jks|keystore|p12|p8|mobileprovision)$"))
(allow file-read-data file-read-xattr
  (literal (home "/.d3nexus/personas.json"))
  (regex #"/\.env\.(example|sample|template|dist)$"))
(if claude?
  (begin
    (allow file-read-data file-read-xattr (literal (home "/Library/Keychains/login.keychain-db")))
    (deny file-read-data file-read-xattr
      (subpath (home "/Library/Application Support/kiro-cli"))
      ;; the keys of the tool server of a running IDE, and what other sessions read and wrote
      (regex (home-regex "/\\.claude/(ide|projects|history\\.jsonl)(/|$)")))
    (allow file-read-data file-read-xattr (subpath (param "PROJECT"))))
  (begin
    (deny file-read-data file-read-xattr
      (subpath (home "/.claude")) (regex (home-regex "/\\.claude\\.json")))))
(allow file-read-data file-read-xattr (subpath (param "COPY")) (subpath (param "TMP")))

;; --- Writing -------------------------------------------------------------------------------
(deny file-write*)
(allow file-write*
  (subpath (param "COPY")) (subpath (param "TMP"))
  ;; macOS mktemp ignores TMPDIR when it gets no template
  (regex #"^/private/var/folders/[^/]+/[^/]+/T/tmp\.[A-Za-z0-9]+(/|$)")
  (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (literal "/dev/ptmx")
  (literal "/dev/dtracehelper") (regex #"^/dev/ttys[0-9]+$") (regex #"^/dev/fd/"))
;; The state folder of a CLI steers its later sessions: programs, start files, memory, settings. It is
;; closed, and only what the CLI cannot do without is open. PROJECT is where Claude keeps long command
;; output of this copy; without it Claude cuts such output and does not say so.
(if claude?
  (allow file-write*
    (subpath (home "/Library/Caches/claude-cli-nodejs")) (subpath (param "PROJECT")))
  (allow file-write*
    (subpath (home "/Library/Caches/kiro-cli"))
    (regex (home-regex "/Library/Application Support/kiro-cli/(data\\.sqlite3[^/]*|[^/]*\\.lock)$"))
    (regex (home-regex "/Library/Application Support/kiro-cli/run-receipts(/|$)"))
    (regex (home-regex "/Library/Application Support/kiro-cli/run/(turn-markers(/|$)|\\.[^/]*\\.heartbeat$)"))))
(deny file-write* (subpath (string-append (param "PROJECT") "/memory")))
;; the marker says who owns the copy; .git says which repository later git commands use
(deny file-write*
  (literal (string-append (param "COPY") "/.d3nexus_review_worktree"))
  (literal (string-append (param "COPY") "/.git")))

;; --- Programs, services and signals --------------------------------------------------------
;; `open` and Apple events make another process, outside this sandbox, do the work
(deny lsopen) (deny appleevent-send) (deny job-creation)
;; TIOCSTI types into the terminal from which the review was started
(deny file-ioctl (ioctl-command TIOCSTI))
;; so do the sockets of Docker, tmux and the SSH agent
(deny network-outbound
  (regex #"/docker\.sock$" #"/tmux-[0-9]+/" #"/com\.apple\.launchd\.[^/]+/Listeners$" #"/ssh-[^/]+/agent\.[0-9]+$"
         #"/docker\.raw\.sock$" #"/podman[^/]*\.sock$" #"/S\.gpg-agent[^/]*$" #"/agent\.sock$" #"/socket\.ssh$"))
(deny process-exec
  (literal "/usr/bin/ssh") (literal "/usr/bin/osascript") (literal "/bin/launchctl")
  (regex #"/git-remote-(http|https|ftp|ftps)$") (regex #"/git-credential-[a-z]+$") (regex #"/bin/gh$"))
(if claude?
  #t
  (begin
    (deny process-exec (literal "/usr/bin/security"))
    (deny mach-lookup
      (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd.xpc")
      (global-name "com.apple.securityd"))))
(deny signal)
(allow signal (target same-sandbox))
;; the environment of the program that starts the review still holds the variables that were removed;
;; one of these two rules alone does not hide it
(deny process-info-pidinfo)
(allow process-info-pidinfo (target same-sandbox))
(deny sysctl-read (sysctl-name-prefix "kern.procargs"))
```

## Definition of Done

- [x] The code and the example file are readable, and each listed secret is refused, under both rules (V2) — exit 0, 11 passed (RVI-HP-08)
- [x] Secret variables do not reach the CLI, and its own login does (V2) — exit 0, 11 passed (RVI-EC-10)
- [x] The strip removes five untracked entries and leaves the tracked file, the example and the target of the link (V2) — exit 0, 11 passed (RVI-EC-11)
- [x] Here documents work in the copy, and every file in the public temporary folders is refused (V2) — exit 0, 11 passed (RVI-EC-13; sh, bash, zsh print 42 in the copy)
- [x] The private folder is gone after each kind of end (V2) — exit 0, 11 passed (RVI-ST-10)
- [x] Writing works in the copy, in the private folder and in the session files of the CLI only; what later sessions of the CLI run or believe is refused (V2) — exit 0, 11 passed (RVI-AR-05)
- [x] No way out through `open`, sockets, `ssh`, `osascript`, `launchctl`, `gh` or the terminal works (V2) — exit 0, 11 passed (RVI-AR-06)
- [x] Claude reads its one keychain file and changes none (V2) — exit 0, 11 passed (RVI-AR-07)
- [x] Signals and children keep to the limits (V2) — exit 0, 11 passed (RVI-AR-08)
- [x] A caller in the home of an agent profile gets the real home and its protection (V2) — exit 0, 11 passed (RVI-AR-12)
- [x] The environment of a program outside stays hidden (V2) — exit 0, 11 passed (RVI-AR-13)
- [x] The report of row V5 says `11 passed` and no test was skipped on this machine (V5) — exit 0, 11 passed, skipped="0" in the report
- [x] The static checks pass on the files of this task (V4) — exit 0 (ruff check, ruff format --check, mypy, check_exposure)
- [x] The eleven assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-07.xml` (V5) — exit 0, tests="11" failures="0", written 2026-12-26 03:16

## Dependencies & Blockers

- Blocked by: [Task 04](../../epic/reviewer_isolation/task_04_review_copy.md)
- Blocked by: [Task 05](../../epic/reviewer_isolation/task_05_stage4_one_epic.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

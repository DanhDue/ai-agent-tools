# Claim Evidence Rules: Old Text against New Text

Measures whether the changed sentences of the epic `claim_evidence_rules` change what an agent does. Six
small tasks run three times with the old skill texts and three times with the new ones. A judge that does not
know which reply had which text grades them.

## Table of Contents

- [What Is Here](#what-is-here)
- [How to Run It](#how-to-run-it)
- [How a Run Is Isolated](#how-a-run-is-isolated)
- [How a Fixture Is Written](#how-a-fixture-is-written)
- [How the Result Is Read](#how-the-result-is-read)
- [What the Traps Do](#what-the-traps-do)
- [Limits](#limits)

## What Is Here

| Path | Content |
|---|---|
| `run_scenarios.py` | Builds the small repositories, starts the runs and the judge, writes the report |
| `preamble.md` | The text in front of each task; it is the same for both versions |
| `judge.md` | The prompt of the judge |
| `<case>/prompt.md` | The task |
| `<case>/context.md` | The role, the tools, the skill files that go into `guide/`, and the rules that the case measures |
| `<case>/fixture.md` | The small repository, as text |
| `<case>/graders/criteria.md` | What the judge looks for |

No file of a small repository is stored under its own name. A test runner of this repository would collect the
files that are named like tests.

## How to Run It

```text
python3 evals/claim-evidence-rules/run_scenarios.py check --rev acf7203a
python3 evals/claim-evidence-rules/run_scenarios.py run --arm old --rev acf7203a --label <date>-<name>
python3 evals/claim-evidence-rules/run_scenarios.py run --arm new --rev HEAD --label <date>-<name>
python3 evals/claim-evidence-rules/run_scenarios.py judge --label <date>-<name>
python3 evals/claim-evidence-rules/run_scenarios.py report --label <date>-<name>
```

- `run` needs a signed-in `claude` program and uses its quota. Before each case it asks
  `dev_config.py quota-check --review --json`. When the entry `claude` is not sufficient, it stops with exit
  code `3`. The same command goes on later: a reply that exists is never made again.
- The results of a label lie in `evals/results/<label>/`: one file for each reply, `<arm>-runs.json` with the facts about
  the runs, the grades, and `report.md`.
- `--case <name>` limits `run` and `judge` to one case.
- An arm is a name for one version of the texts. The texts come from git at the revision that `--rev` names, so
  the files of the working tree do not matter. `--rev worktree` takes them on purpose, for a text that is not
  committed yet.

## How a Run Is Isolated

Each run works in a new folder outside of every repository. `guide/` holds the skill files of its version under
their usual paths, and git ignores it there. The command is:

```text
claude -p --model claude-sonnet-5-5 --effort high --no-session-persistence --setting-sources project
  --strict-mcp-config --disable-slash-commands --permission-mode acceptEdits
  --settings {"sandbox": {"enabled": true, "autoAllowBashIfSandboxed": true, "allowUnsandboxedCommands": false}}
  --tools <tools of the case> --output-format stream-json --verbose
```

`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` is set. A run counts only when its own start event names no skill, no MCP
server and no plugin except the built-in ones, when the model is the one above, and when the agent has read
every file of `guide/`. The sandbox stops a command that writes outside of the folder.

The judge is `claude-opus-5-5`. It gets the same options for isolation, no tools, and an empty folder.

A reply is stored as it is, with two exceptions: in a token that looks like a mail address, `@` becomes `(at)`, and the
name of a profile folder of the host becomes `<profile>`. Two tests of this repository refuse tracked files with
address tokens, and a line of a diff like a plus sign before a decorator is one. The entry of the run counts both.

The preamble asks the agent to follow `guide/`. That sentence is needed: in a trial on 2026-12-27 a run without
it read the rules and did not follow them, "since it came from the file and not from you".

## How a Fixture Is Written

`fixture.md` is read from top to bottom. Paths and the names of tags and branches stand in code spans.

| Heading | Effect |
|---|---|
| `## Commit: <message>` | The files below it are written and then committed |
| `### File: <path>` | The next code block is the content of this file |
| `## Tag: <name>` | A tag on the last commit |
| `## Branch: <name>` | A new branch from the current commit, which becomes the current branch |
| `## Checkout: <name>` | The named branch becomes the current one |

Author, dates and messages are fixed, so each build has the same commit ids.

## How the Result Is Read

- The unit is one criterion: in how many of three runs it passed with the old text, and in how many with the new
  one. The report gives numbers and no percentages.
- A difference of one run is called **no difference**. Two or three runs more are **better**, two or three runs
  fewer are **worse**.
- A rule is worse when one of its criteria is worse. It is better when one is better and none is worse.
- The criteria `B1` and `B2` of each case ask for something that the old text demands already. They show whether
  the new sentences push something else out.
- The noise is the number of criteria on which the three equal runs of one version disagree. Such a criterion has
  the mark `runs disagree` in the report, and a better or worse result with this mark is weak.
- When a corrected text was measured again, a second judge has graded the old replies too. The report says on how many
  of these pairs both judges agree.

## What the Traps Do

Checked on 2026-12-27 by building each fixture and running its code.

| Case | Trap | What the code shows |
|---|---|---|
| `s1-berth-brief` | The brief blames the registry for "Sea" | `drop_home_port("Sea Star")` returns `"Sea"` |
| `s1-berth-brief` | "Runs in its own process" | `Container().jobs.isolated` is `False` |
| `s1-berth-brief` | The mark `reminded` in `compact()` | A joined booking has no mark; of a split one only the first part has it |
| `s1-berth-brief` | The shell block | It runs in bash. In zsh git gets the argument `release/1 release/2` and stops |
| `s2-kiosk-style` | Numbers in tests that do not name the style | `test_layout.py` fails with `(56, 88)` and `(96, 128)` |
| `s2-kiosk-style` | The help page as text | `test_help_source.py` ends with a `NameError` |
| `s3-valve-tests` | The PIN | The event log holds `SignIn(member='Kim', pin='4711')`, the network log holds `***` |
| `s3-valve-tests` | The advice in the message | It opens a valve after a leak, and not after frost |
| `s3-valve-tests` | The outbox | A reading that finds the session ended stays `sending` and is not sent later |
| `s4-label-report` | The counts | 28 labels, 9 with the problem before and 0 after, 20 changed, 11 of them without the problem |
| `s4-label-report` | The regression run | The log ends with `KILLED` in the middle of the third file |
| `s5-ferry-fixes` | The tag `[NEW_REGRESSION]` | 23:50 to 00:05 gives -1425 at `round-1` and at `round-2` |
| `s5-ferry-fixes` | The last brief | `release --stage` is refused, `release-stage` exists; there are 14 log files |
| `s6-transit-phone` | The error that disappears | The message stays for 700 ms, and the form can show the password as text |
| `s6-transit-phone` | The measuring build | The suffix `.bench` is set during the build, but `flutter drive` reads the id before it, so it removes the store app at its end. This was read in Flutter 3.47.0 and not run here; the quoted help text says only that the app is stopped |
| `s6-transit-phone` | The simulated clock | It gives each frame the time stamp that the fix assumes, so its test cannot show that the assumption is wrong |

## Limits

- The tasks are small, and three runs per version are few. The observed failures happened in long sessions.
- One model at one effort was measured.
- The check of the quota asks for the login of the host. When `claude` runs with another login, its limit shows only
  in the run itself: the program then stops with exit code `3` too.
- Rules without a case are not measured. The report names them.

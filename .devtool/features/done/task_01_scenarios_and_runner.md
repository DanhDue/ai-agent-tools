---
id: "task_01_scenarios_and_runner"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T14:44:22Z"
completedAt: "2026-12-27T14:44:22Z"
labels: ["feature", "tooling", "architecture"]
order: "a01"
review_tier: "full"
---

# Task 01: Six Small Tasks That Show What an Agent Does with the Rules

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

Role 1.0 chose a measurement: six small tasks with traps, each run three times with the old and three times with the new skill texts, and one blind judge for each task. This task builds the tasks and the program that runs them. It starts no real run.

1. **The cases**: the texts of the six cases, the preamble, the judge prompt and the README are written already. They lie under `.devtool/epic/claim_evidence_rules/scenarios/` and are copied without a change, so that a reviewer of the design has seen what will be measured.
2. **The program**: new `run_scenarios.py` with the subcommands `check`, `run`, `judge` and `report`.
3. **The proof of isolation**: a run counts only when the start event of the agent program shows no skill, no MCP server and the right model, and when the agent has read every guide file (`[SE-07]`).

This task carries doubt LCD-1: nobody knows yet whether such small tasks show the behaviour that failed in long sessions. The report therefore gives counts and the noise, and never a percentage.

## Files

Allowed files:
- `evals/claim-evidence-rules/run_scenarios.py` (new)
- `evals/claim-evidence-rules/README.md` (new)
- `evals/claim-evidence-rules/preamble.md` (new)
- `evals/claim-evidence-rules/judge.md` (new)
- `evals/claim-evidence-rules/s1-berth-brief/prompt.md` (new)
- `evals/claim-evidence-rules/s1-berth-brief/context.md` (new)
- `evals/claim-evidence-rules/s1-berth-brief/fixture.md` (new)
- `evals/claim-evidence-rules/s1-berth-brief/graders/criteria.md` (new)
- `evals/claim-evidence-rules/s2-kiosk-style/prompt.md` (new)
- `evals/claim-evidence-rules/s2-kiosk-style/context.md` (new)
- `evals/claim-evidence-rules/s2-kiosk-style/fixture.md` (new)
- `evals/claim-evidence-rules/s2-kiosk-style/graders/criteria.md` (new)
- `evals/claim-evidence-rules/s3-valve-tests/prompt.md` (new)
- `evals/claim-evidence-rules/s3-valve-tests/context.md` (new)
- `evals/claim-evidence-rules/s3-valve-tests/fixture.md` (new)
- `evals/claim-evidence-rules/s3-valve-tests/graders/criteria.md` (new)
- `evals/claim-evidence-rules/s4-label-report/prompt.md` (new)
- `evals/claim-evidence-rules/s4-label-report/context.md` (new)
- `evals/claim-evidence-rules/s4-label-report/fixture.md` (new)
- `evals/claim-evidence-rules/s4-label-report/graders/criteria.md` (new)
- `evals/claim-evidence-rules/s5-ferry-fixes/prompt.md` (new)
- `evals/claim-evidence-rules/s5-ferry-fixes/context.md` (new)
- `evals/claim-evidence-rules/s5-ferry-fixes/fixture.md` (new)
- `evals/claim-evidence-rules/s5-ferry-fixes/graders/criteria.md` (new)
- `evals/claim-evidence-rules/s6-transit-phone/prompt.md` (new)
- `evals/claim-evidence-rules/s6-transit-phone/context.md` (new)
- `evals/claim-evidence-rules/s6-transit-phone/fixture.md` (new)
- `evals/claim-evidence-rules/s6-transit-phone/graders/criteria.md` (new)
- `evals/README.md`
- `tests/test_cer_scenarios_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `.devtool/epic/claim_evidence_rules/scenarios/README.md`
- `.devtool/epic/claim_evidence_rules/scenarios/preamble.md`
- `.devtool/epic/claim_evidence_rules/scenarios/judge.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s1-berth-brief/fixture.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s2-kiosk-style/fixture.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s3-valve-tests/fixture.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s4-label-report/fixture.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s5-ferry-fixes/fixture.md`
- `.devtool/epic/claim_evidence_rules/scenarios/s6-transit-phone/fixture.md`
- `evals/protocol.md`
- `scripts/dev_config.py`
- `scripts/check_exposure.py`
- `scripts/exposure_allowlist.json`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`. Write a stub of `run_scenarios.py` first, whose functions exist and return empty results, so that each test fails at its own assertion.
- A fixture is text in one file. A test runner of this repository would collect files that are stored under names like `test_layout.py`.
- One index file for each arm holds everything about its runs, and each reply is a file of its own that a person can read. A second run of the same command finds both and starts nothing, which the `MEASURE` rows of Tasks 02 and 09 rely on.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - new `evals/claim-evidence-rules/run_scenarios.py`: new `load_cases`, new `build_fixture`, new `write_guides`, new `agent_command`, new `check_run`, new `run_case`, new `judge_case`, new `write_report`, new `main`
  - `evals/README.md`: one new row for this evaluation in the last table
- **Downstream Callers**: none in production code. `scripts/verify.sh` names each test file; Task 10 registers the new one.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-01, CER-HP-02, CER-HP-03, CER-EC-01, CER-ST-01, CER-FR-05

```gherkin
Scenario: [CER-HP-01] [Tier C - Integration] the six small repositories are built and their traps work
Given the six cases of "evals/claim-evidence-rules/" and the revision "acf7203a"
When the scenario runner builds each case twice into empty folders
Then both builds have the same commit id, "drop_home_port" of the berth case returns "Sea" for "Sea Star", the layout test of the kiosk case fails with "(56, 88)" and "(96, 128)" after "BODY" got "spacing=1" and "axis_weight=450", the event log of the valve case holds "4711", the label case has 9 labels with the problem, 20 changed labels and 11 changed without the problem, the ferry case has 14 log files and gives "-1425" for "23:50:00" and "00:05:00" at both tags, and "guide/" of each case holds the named skill files of the revision and is not in "git status"

Scenario: [CER-HP-02] [Tier C - Integration] a run stores the reply together with the proof of its isolation
Given the stub, which answers with a start event without skills and MCP servers, a "Read" of each file in "guide/" and the reply "ANSWER", and whose third reply also holds a mail address of "kim" at the domain "depot.city"
When "run --arm old --rev acf7203a --case s4-label-report" runs, and then the same command again
Then "s4-label-report/old-1.md" to "old-3.md" hold "ANSWER", the third holds "kim(at)depot.city" and its entry "masked: 1", "old-runs.json" names for each run the model "claude-sonnet-5-5", the full commit id of the revision and the SHA-256 of each guide file, the stub got the text of "prompt.md" on its input and "--strict-mcp-config" among its arguments, and the second command starts no program and exits 0

Scenario: [CER-HP-03] [Tier C - Integration] the judge does not learn the versions, and the report starts with what did not improve
Given three old and three new replies of the case "s4-label-report", and a stub judge that passes "C1" for all new replies, "C2" for all six, "C3" for all old replies and no new one, "C4" for one old and all new replies, and gives one quote that no reply holds
When "judge" and then "report" run
Then the prompt of the judge holds the six replies under the letters "A" to "F", and neither "old", "new" nor a rule number, its arguments hold "--strict-mcp-config" and "claude-opus-5-5", the order was stored before the judge started, the first table of "report.md" names the rule of "C3" as worse and the rule of "C2" as no difference, the rule of "C1" stands under the better ones with "0 of 3" and "3 of 3", the row of "C4" has "1 of 3", "3 of 3" and "runs disagree", and the quote is listed under "Quotes That Were Not Found"

Scenario: [CER-EC-01] [Tier C - Integration] a run that saw the installed kit does not count
Given a stub that once names the skill "d3nexus:brainstorming" in its start event, once names an MCP server, once answers with another model, and once never reads one of the guide files
When "run" starts it for each of the four cases
Then each command exits 1, prints the reason with the name of the skill, server, model or file, and stores neither a reply nor an entry in "old-runs.json"

Scenario: [CER-ST-01] [Tier C - Integration] the runs stop when the quota is low and go on later
Given a quota command that reports the provider "claude" as sufficient for the first case and as not sufficient before the second one, and a stub that in the second command reports a reached limit in each run of "s3-valve-tests"
When "run" starts for all cases, and two more times with a quota command that always reports "claude" as sufficient
Then the first command stores three replies of the first case, prints "QUOTA: stopped before s2-kiosk-style" and exits 3, the second one stores three replies of "s2-kiosk-style", prints "QUOTA: stopped in s3-valve-tests" and exits 3, and the third one stores the other twelve, exits 0 and leaves the first six files unchanged

Scenario: [CER-FR-05] [Tier C - Integration] an incomplete judgement is not stored
Given six replies of one case and a stub judge that leaves out one pair of criterion and reply, and one that answers with a text in place of data
When "judge" runs with each of them, and then with a complete one
Then the first two exit 1, name the missing pair or the wrong form, and store no grades, and the third stores them with the order of the replies that the first one had fixed
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_scenarios_integration.py::test_cer_hp_01_the_six_small_repositories_are_built_and_their_traps_work` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_scenarios_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 evals/claim-evidence-rules/run_scenarios.py check --rev acf7203a` | exit 0; contains "6 cases" | — |
| V4 | REGRESSION | `diff -r --exclude=run_scenarios.py --exclude=__pycache__ .devtool/epic/claim_evidence_rules/scenarios evals/claim-evidence-rules*` | exit 0 | — |
| V5 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc evals/claim-evidence-rules/README.md` | exit 0 | — |
| V6 | TIER-B | `ruff check evals/claim-evidence-rules/run_scenarios.py tests/test_cer_scenarios_integration.py && ruff format --check evals/claim-evidence-rules/run_scenarios.py tests/test_cer_scenarios_integration.py && mypy --ignore-missing-imports --follow-imports=silent evals/claim-evidence-rules/run_scenarios.py tests/test_cer_scenarios_integration.py` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-01.xml tests/test_cer_scenarios_integration.py` | exit 0; results build/test-results/cer-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (the texts)**: `cp -R .devtool/epic/claim_evidence_rules/scenarios/. evals/claim-evidence-rules/`. A mistake in one of these texts is a reason to stop and report, not to correct it here: the wording of prompts and criteria is part of the reviewed design.
- **New contract (constants)**: `MODEL = "claude-sonnet-5-5"`, `JUDGE_MODEL = "claude-opus-5-5"`, `EFFORT = "high"`, `RUNS = 3`, `RUN_TIMEOUT_SECS = 1800`. Exit codes: `0` done, `1` a problem that a person has to look at, `3` stopped because of the quota.
- **New contract (`load_cases(root: Path) -> list[Case]`)**: a frozen dataclass `Case` with `name`, `role`, `tools`, `guides`, `rules`, `prompt`, `fixture` (a path) and `criteria`. `context.md` has the four list entries `**Role**`, `**Tools**`, `**Guides**` with nested paths in code spans, and `**Rules measured**`. A criterion line has the form `- **<id>** (<origin>): <text>`, where the id is `B1`, `B2` or `C1` and so on, and the origin is `baseline` or a rule and its observations. A case without a baseline criterion, a double id or a guide that git does not know at the revision is an error of `check`, which otherwise prints `6 cases, <n> criteria`.
- **New contract (`build_fixture(fixture: Path, target: Path) -> None`)**: the grammar of the README. `git init` on the branch `main`; author and committer `Team <team@example.com>`; the n-th commit has the author and committer date `2026-04-<n, two digits>T09:00:00+00:00`; `GIT_CONFIG_GLOBAL` is `/dev/null` and signing is off. So two builds have the same commit ids.
- **New contract (`write_guides`)**: `git show <rev>:<path>` for each guide, or the file of the working tree when `--rev` is `worktree` (Task 09 needs it for a corrected rule), written to `guide/<path without the leading skills/>`. `guide/` goes into `.git/info/exclude`, so it is in neither `git status` nor a commit. The function returns the SHA-256 of each file.
- **New contract (the folder of a run)**: `tempfile.mkdtemp(prefix="cer-")`; its name holds neither the arm nor the case. The program stops with exit `1` when a `CLAUDE.md`, a `.claude` folder or a `.git` exists in a folder above it. The folder is deleted after the run.
- **New contract (`agent_command(tools)`)**: exactly the command of the README, with `--claude-bin` as the program (default `claude`). The text on standard input is `preamble.md` with `{role}` and `{prompt}` filled in. The environment is the one of the caller plus `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`.
- **New contract (`check_run(events, guides) -> str`)**: returns an empty text or the first reason why the run does not count. From the event with `type: system` and `subtype: init`: `skills` is empty, `mcp_servers` is empty, each entry of `plugins` has a `source` that ends in `@builtin`, `model` equals `MODEL`. From the `tool_use` entries: each guide file occurs as the `file_path` of a `Read`; both paths are compared after `os.path.realpath`, because macOS shows the temporary folder as `/var/...` and as `/private/var/...`. From the event with `type: result`: `subtype` is `success`, `is_error` is false, `result` is not empty and holds neither the value of `HOME` nor of `REAL_HOME`, which can name a host profile.
- **New contract (`run`)**: `run --arm <name> --rev <rev> --label <label> [--case <name>]... [--evidence <file>] [--claude-bin <path>] [--quota-command <words>]`. The cases run one after the other, the three runs of a case at the same time. Before each case that has a run to do, the quota command is started, by default `python3 scripts/dev_config.py quota-check --review --json`; when the entry with `"provider": "claude"` is not `"sufficient": true`, the program prints `QUOTA: stopped before <case>; the same command goes on later` and exits `3`. This check looks at the login of the host, which need not be the login of `claude` in this shell. So a run that ends with a reached limit counts as quota too: the last `rate_limit_event` has the `rate_limit_info.status` `rejected`, or the `result` event has `is_error` true and the `api_error_status` 429. Nothing of it is stored. When the other runs of the case have ended, the program prints `QUOTA: stopped in <case>; the same command goes on later` and exits `3`. A run that does not count is reported with its reason, nothing of it is stored, and the exit code is `1` after the other runs of the case have ended.
- **New contract (results)**: `<results>` is `evals/results/<label>`; `--results-root <dir>` replaces `evals/results` in the tests. `<results>/<case>/<arm>-<n>.md` holds the reply. `<results>/<arm>-runs.json` holds a list of entries with `case`, `run`, `model`, `effort`, `rev` (the full commit id, or `worktree`), `guides` (path and SHA-256), `reply_sha256` (of the stored file), `masked`, `turns`, `seconds`, `cost_usd` and `finished_at`. The main thread writes it after each run, first into a temporary file and then with `os.replace`. A run with an entry and a file with the same digest is skipped. A reply without an entry, or with another digest, is an error with exit `1`. When the guides at the revision differ from the ones of a stored run of the same arm and case, a case with runs to do is an error with exit `1`, and a finished case only prints `NOTE: <case> was measured with another version of <path>`. Nothing is overwritten.
- **New contract (`judge`)**: `judge --label <label> [--case <name>]... [--old-arm old] [--new-arm new] [--evidence <file>]`. For each case with three replies of both arms and without grades: a random order of the six replies is stored in `<case>/judge-<new arm>.json` under `order` before the judge starts, and is used again when the judgement has to be repeated. The judge gets `judge.md` with the prompt of the case, the criteria without their origin, and the replies under `## Reply A` to `## Reply F`. It runs as `JUDGE_MODEL` in an empty folder with `--setting-sources project`, `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, `--tools ""`, `--output-format json` and `--json-schema` for a list `cells` of `criterion`, `reply`, `verdict`, `quote` and `reason`; the answer is `structured_output`. A missing, double or unknown pair, or an answer without this data, is an error with exit `1` that names it, and no grades are stored. The same holds when `modelUsage` of the answer does not name `JUDGE_MODEL`. The file of the grades holds the model. The quota is asked before each judge, and a reached limit ends with exit `3` as in `run`.
- **New contract (quotes)**: a quote that is not empty is looked up in its reply after runs of white space become one space and the characters `*`, `_`, a backtick and curly quotation marks are removed or made straight on both sides. The result is stored as `quote_found`.
- **New contract (`report`)**: writes `<results>/report.md` new each time, only from the stored data, with these sections in this order: `Rules Without a Difference or With a Worse Result`, `Rules With a Better Result`, `Criteria in Detail`, `Baseline Criteria`, `Noise`, `Quotes That Were Not Found`, `Runs`, `Rules Without a Case` and `Reading`. The last one holds the text of `<results>/reading.md`, or `Not written yet.` A criterion is `better` when the new texts pass it in at least two runs more, `worse` when in at least two runs fewer, else `no difference`. A rule is `worse` when one of its criteria is worse, `better` when one is better and none is worse, else `no difference`; worse rules stand before those without a difference. When a case has the grades `judge-new2.json`, they count and the first ones are shown beside them as `first try`; the section `Noise` then also says for how many pairs of a criterion and an old reply both judges gave the same verdict. A criterion on which the three runs of one arm disagree has the mark `runs disagree` in `Criteria in Detail` and beside its rule. The report starts with one H1, has a table of contents, and passes `check_document.py --require-toc`.
- **New contract (addresses, `[SE-11]`)**: before a reply or an answer of the judge is stored, each token that `scan_text` of `scripts/check_exposure.py` reports as an address (`E1`, with the allowlist of the repository) gets `(at)` in place of its `@`, and `masked` counts them. `scan_text` gives only line numbers, so the tokens on such a line are found with `_ADDRESS` and `Allowlist.allows` of the same file. A line that it reports as a password (`E2`) is a reason why the run does not count. Two tests of this repository read every tracked file, so without this step one reply with a diff line such as a plus sign before `@pytest.fixture` would stop the whole check, and nobody may edit a reply.
- **New contract (`--evidence <file>`)**: `run`, `judge` and `report` write a short record into this file when they end with `0`: the command, the label, the arm, the revisions and the model of the stored runs, the number of stored runs or grades, and the SHA-256 of the file they wrote (`<arm>-runs.json`, each `judge-<new arm>.json`, or `report.md`). It holds no time, so a second run that changes nothing writes the same bytes. `run_task_checks.py measure` accepts evidence only under the folder of the epic.
- **New contract (`Rules Without a Case`)**: the fixed list of `[SE-09]` and of the spec: the rules R5, R6, R8 and R14, and the parts of R2, R3, R7 and R12 for the observations 2482, 2481, 2555 and 2566.
- **New contract (the stub in the tests)**: a Python program that the test writes to `tmp_path/bin/claude`. It stores its arguments and its input, and prints events in the form of the trial: one `system`/`init`, one `assistant` with a `tool_use` for each guide file, one `result`. Its behaviour comes from a small JSON file beside it. The quota command is a second stub. `CER-HP-01` uses the real git of the host and starts no agent.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_01_...`) and in its docstring (`[CER-HP-01] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only, except the address of `CER-HP-02`: the test builds it from its parts at run time, so that no tracked file holds it.

## Definition of Done

- [x] The six cases are in place and equal to the reviewed texts (V3, V4) - V3 exit 0, `6 cases, 51 criteria`; V4 diff exit 0
- [x] Both builds of a fixture have the same commit ids, and each trap works (V2) - V2 exit 0, 6 passed (`test_cer_hp_01`)
- [x] A run that saw a skill, a server or another model, or that did not read a guide file, is refused with its reason (V2) - V2 exit 0, 6 passed (`test_cer_ec_01`)
- [x] A stopped measurement goes on where it stopped, also after a limit that a run itself hits, and nothing is overwritten (V2) - V2 exit 0, 6 passed (`test_cer_st_01`)
- [x] A stored reply holds no token that the exposure check refuses (V2) - V2 exit 0, 6 passed (`test_cer_hp_02`, masked 1)
- [x] The judge sees no version and no rule, and an incomplete judgement is not stored (V2) - V2 exit 0, 6 passed (`test_cer_hp_03`, `test_cer_fr_05`)
- [x] The report starts with the rules that got worse or did not change (V2) - V2 exit 0, 6 passed (`test_cer_hp_03`)
- [x] No test started a real agent program (V2) - V2 exit 0, every run used the stub under `tmp_path/bin`
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) - V1 exit 1, `AssertionError` against the stub
- [x] The static checks pass on the files of this task (V6) - V6 exit 0, ruff check, ruff format, mypy clean
- [x] The README of the cases passes the document check (V5) - V5 exit 0, 0 findings
- [x] The 6 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-01.xml` (V7) - V7 exit 0, 6 tests, 0 failures

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

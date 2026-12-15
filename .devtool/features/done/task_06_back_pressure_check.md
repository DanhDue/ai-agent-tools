---
id: "task_06_back_pressure_check"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T11:45:34Z"
completedAt: "2026-12-15T11:45:34Z"
labels: ["architecture", "back_pressure"]
order: "a06"
review_tier: "full"
---

# Task 06: The Back-Pressure Check: Count, Status Line, Exit Codes and Release

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

Nothing counts the epics that finished Stage 3 and wait for Role 1.0. This task adds the command that counts them from the gate ledger, compares the count with the charter's limit and prints one `BACK_PRESSURE:` line; on the strict tier or under Full Auto a full queue stops with exit code 2 until Role 1.0 releases it. This task carries LCD-1: the HLD Status line on the primary checkout is the landed signal.

## Files

Allowed files:
- `scripts/back_pressure.py` (new)
- `bin/d3nexus`
- `tests/test_pcb_back_pressure_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `scripts/resume_context.py`
- `scripts/full_auto_mode.py`
- `scripts/dev_config.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The command only reads the ledger and prints; recording a pending decision is the caller's job, the split `dev_config.py quota-check` already has.
- The limit fires when the count has reached it, because the epic about to open would be one more (decision P3 of the spec).
- A release is bound to one epic and to the queue it was given for: if another epic joins, the check stops again.
- LCD-1: the landed signal was run against the real ledger of this repository (21 epics with Gate 4, all `Done`, count 0). It was not checked for a squash merge, an abandoned epic or an epic of another repository. Implement the signal exactly as stated; if a fixture cannot be built to match a scenario, stop and report.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/back_pressure.py` (new): `Evaluation`, `has_landed`, `awaiting_epics`, `evaluate`, `main`.
  - `bin/d3nexus` (83 lines): the subcommand mapping (the entry `"audit-epic"` is at L15); one new entry.
- **Downstream Callers**: `lifecycle_runner.py` (Task 08) calls `evaluate`; Role 2.1 and Role 2.2 run the command at Gate 2 and at a fresh Stage 3 entry (prose of Task 09).
- **Cross-Platform Bridges**: the `BACK_PRESSURE:` line on standard output and the exit code; `.devtool/state/back_pressure_releases.jsonl`.
- **Target Coverage Threshold**: each row of the status table, each exclusion of the count and each refusal of `--release` has a test.

### BDD SCENARIOS

Covers: PCB-HP-06, PCB-HP-07, PCB-HP-08, PCB-HP-09, PCB-EC-08, PCB-EC-09, PCB-ST-01, PCB-ST-02, PCB-ST-03, PCB-ST-04, PCB-ST-09, PCB-AR-09, PCB-FR-03, PCB-FR-04, PCB-FR-07

```gherkin
Scenario: [PCB-HP-06] [Tier C - Integration] A queue below the limit is ok
Given the queue fixture with the oss charter, where the HLD of "gamma" says "- **Status**: Done"
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=oss epics=alpha,beta release=none"

Scenario: [PCB-HP-07] [Tier C - Integration] A full queue warns on a lenient tier
Given the queue fixture with the oss charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"

Scenario: [PCB-HP-08] [Tier C - Integration] A full queue stops on the strict tier
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=none"

Scenario: [PCB-HP-09] [Tier C - Integration] Role 1.0 releases a stop for one epic
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed with demo'"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=recorded"
And ".devtool/state/back_pressure_releases.jsonl" holds one JSON line with "epic" "demo", "awaiting" ["alpha", "beta", "gamma"] and "confirm_text" "Proceed with demo"
When the back-pressure command runs again with "--epic demo"
Then it exits with code 0 and prints the same line

Scenario: [PCB-EC-08] [Tier C - Integration] The count skips revoked, landed and opening epics and keeps an epic with no HLD
Given the queue fixture with the oss charter and these further ledger entries: a Gate 4 revocation for "beta" after its approval, a Gate 4 entry for "delta" whose HLD says "- **Status**: done — released", a Gate 4 entry for "ghost" that has no epic directory, a Gate 4 entry for "eps-ilon" whose directory is "eps_ilon" with the Status "Packaged", a Gate 4 entry for "the_ta" followed by a Gate 4 revocation for "the-ta" where the HLD of "the_ta" says "- **Status**: Packaged", a Gate 4 entry for "kappa" whose HLD says "**Status:** `Done`", and a Gate 4 entry for "demo"
When the back-pressure command runs with "--epic demo"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss epics=alpha,eps-ilon,gamma,ghost release=none"

Scenario: [PCB-EC-09] [Tier C - Integration] Without a charter the defaults apply and the tier is none
Given the queue fixture with no charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=none epics=alpha,beta,gamma release=none"
Given a git repository with no charter and no gate ledger
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=0 limit=3 tier=none epics=none release=none"

Scenario: [PCB-ST-01] [Tier C - Integration] Landing an epic frees a place in the queue
Given the queue fixture with the strict charter, for which the back-pressure command with "--epic demo" exits with code 2
When the HLD of "alpha" on "main" changes to "- **Status**: Done" and the command runs again
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=client-production epics=beta,gamma release=none"

Scenario: [PCB-ST-02] [Tier C - Integration] A release stops matching when another epic joins the queue
Given the queue fixture with the strict charter and a release recorded for "demo" while "alpha", "beta" and "gamma" waited
When the ledger gains a Gate 4 entry for "zeta", whose HLD says "- **Status**: Packaged", and the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=4 limit=3 tier=client-production epics=alpha,beta,gamma,zeta release=none"

Scenario: [PCB-ST-03] [Tier C - Integration] A release is refused when the queue is not full
Given the queue fixture with the oss charter, where the HLD of "gamma" says "- **Status**: Done"
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed'"
Then it exits with code 2, stderr contains "nothing to release" and ".devtool/state/back_pressure_releases.jsonl" does not exist
When the command runs with "--epic demo --release" and no "--confirm-text" on the queue fixture with the strict charter
Then it exits with code 2, stderr contains "--confirm-text" and the release file does not exist

Scenario: [PCB-ST-04] [Tier C - Integration] Arming Full Auto turns a warning into a stop
Given the queue fixture with the oss charter, for which the back-pressure command with "--epic demo" prints "status=warn"
When Full Auto Mode is armed for "demo" and the command runs again
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"

Scenario: [PCB-ST-09] [Tier C - Integration] A release recorded after a halt lets the re-armed run pass
Given the queue fixture with the oss charter and Full Auto Mode not armed
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed with demo'"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=recorded"
When Full Auto Mode is armed for "demo" and the command runs with "--epic demo"
Then it exits with code 0 and prints the same line
Given the queue fixture with the strict charter and a release recorded with "--epic my-epic"
When the back-pressure command runs with "--epic my_epic"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=recorded"

Scenario: [PCB-AR-09] [Tier C - Integration] The back-pressure command reads and never writes the ledger
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo"
Then the bytes of ".devtool/state/gate_ledger.jsonl" and of ".devtool/GATE_LEDGER.md", if present, are unchanged, no pending decision file is created and stderr holds no "BACK_PRESSURE:" line
Given a git repository with the oss charter and the HLDs of the queue fixture, whose ".devtool/GATE_LEDGER.md" holds Gate 4 rows for "alpha", "beta" and "gamma" and which has no ".devtool/state/gate_ledger.jsonl"
When the back-pressure command runs with "--epic demo"
Then stdout begins "BACK_PRESSURE: status=warn awaiting=3" and ".devtool/state/gate_ledger.jsonl" still does not exist
Given the queue fixture with the oss charter, whose ".devtool/GATE_LEDGER.md" holds a Gate 4 row for "zeta" that the jsonl file lacks, where the HLD of "zeta" says "- **Status**: Packaged"
When the back-pressure command runs with "--epic demo"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss epics=alpha,beta,gamma,zeta release=none" and the bytes of both ledger files are unchanged

Scenario: [PCB-FR-03] [Tier C - Integration] An invalid charter stops the queue check and cannot be released
Given the queue fixture whose charter is the text "not json"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "charter is not valid JSON"
When it runs with "--epic demo --release --confirm-text 'Proceed'"
Then it exits with code 2, stdout is exactly the stop line and ".devtool/state/back_pressure_releases.jsonl" does not exist

Scenario: [PCB-FR-04] [Tier C - Integration] A malformed ledger line stops the queue check
Given the queue fixture with the oss charter, whose ledger file has the text "not json" as its third line
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "gate ledger: line 3 is not a JSON object"
Given the queue fixture with the strict charter, whose ".devtool/state/back_pressure_releases.jsonl" has the text "not json" as its first line
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "releases: line 1 is not a JSON object"
Given a git repository with the oss charter whose only ledger is ".devtool/GATE_LEDGER.md", in which one data row has the gate "four"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "gate ledger: GATE_LEDGER.md holds a row that cannot be read"
Given the queue fixture with the oss charter, whose ledger file has a fourth line that is a JSON object without a "gate"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stderr contains "gate ledger: line 4 lacks a valid epic or gate"

Scenario: [PCB-FR-07] [Tier C - Integration] Outside a git repository the queue check stops
Given a directory that is not a git repository
When the back-pressure command runs there with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "not inside a git repository"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_back_pressure_integration.py::test_pcb_hp_07_a_full_queue_warns_on_a_lenient_tier` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_back_pressure_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py scripts/test_resume_context.py tests/test_phase2b_cli_and_stage4.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_task_contract_ergonomics_e2e.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/back_pressure.py tests/test_pcb_back_pressure_integration.py && ruff format --check scripts/back_pressure.py tests/test_pcb_back_pressure_integration.py && mypy scripts/back_pressure.py tests/test_pcb_back_pressure_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-B | `ruff check bin/d3nexus && ruff format --check bin/d3nexus` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-06.xml tests/test_pcb_back_pressure_integration.py` | exit 0; results build/test-results/pcb-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`resume_context.py`)**: `scan_gate_ledger(root)` (L1730-L1762) first calls `hydrate_gate_ledger_jsonl_if_needed` (L462), which can rewrite the jsonl file, so this command must not call it. `parse_gate_ledger_markdown(md_path)` reads `.devtool/GATE_LEDGER.md` without writing. An entry has `epic`, `gate` (an integer) and, for a revocation, `status` `REVOKED` and an `approved` text beginning `REVOKED`. `check_gate_approval` treats the latest entry of a gate as the truth. `file_lock(devtool_dir)` is the lock the ledger writers use. Gate entries written in an epic worktree are mirrored into the primary checkout's jsonl file.
- **Source (`full_auto_mode.py`)**: `resolve_primary_repo_root(start_path)` (L126-L165) returns the primary checkout of a worktree; `is_full_auto_armed(root, epic_slug)` (L556-L572) is a pure read of the armed state and its expiry.
- **Source (`bin/d3nexus`)**: a Python script whose dictionary maps a subcommand to a script path relative to the kit root, for example `"audit-epic": "skills/dev-implementation/resources/scripts/audit_epic.py"`. Add `"back-pressure": "scripts/back_pressure.py"` in alphabetical position.
- **New contract — CLI**: `back_pressure.py --epic <slug> [--release --confirm-text <text>]`. Import `resume_context`, `full_auto_mode` and `project_charter` as sibling modules of `scripts/`. Standard output holds exactly one line; reasons go to standard error.
- **New contract — `Evaluation`**: a frozen dataclass with `status: str`, `awaiting: tuple[str, ...]`, `limit: int`, `tier: str`, `released: bool`, `error: str`; `line()` returns `BACK_PRESSURE: status=<status> awaiting=<n> limit=<limit> tier=<tier> epics=<slugs joined by commas|none> release=<recorded|none>`, or, when `error` is not empty, `BACK_PRESSURE: status=stop awaiting=? limit=? tier=? epics=? release=none`; `exit_code()` returns 2 for `stop` and 0 otherwise.
- **New contract — `has_landed(primary_root, slug) -> bool`**: look for `.devtool/epic/<dir>/<dir>.md`, then `<dir>.en.md`, with `<dir>` being the slug, the slug with `-` replaced by `_`, and the slug with `_` replaced by `-`, in that order. No HLD found: False; the epic is counted, because its documents may sit on an unmerged branch, and Role 1.0 removes a stale entry by revoking its Gate 4. Otherwise find the Status line with the forms that `sync_task_status.py` accepts (its `status_patterns`, L1060-L1082; the first is `^((?:>\s*)?(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*)).*$`, case-insensitive): copy those patterns, take the first match in the file, strip whitespace, backticks and double quotes from its value, and return True when the lower-cased value begins with `done`. A HLD without a Status line has not landed.
- **New contract — `awaiting_epics(primary_root, exclude) -> list[str]`**: read the entries of `<primary_root>/.devtool/state/gate_ledger.jsonl` (one JSON object per non-blank line; none when the file does not exist); add every entry of `resume_context.parse_gate_ledger_markdown(<primary_root>/.devtool/GATE_LEDGER.md)`, when that file exists, whose key `(str(timestamp), str(epic), str(gate), str(commit))` no jsonl entry has, the key of `hydrate_gate_ledger_jsonl_if_needed` (L485-L499); order the union by `str(timestamp)`, keeping the given order of equal timestamps. Never create or change either file. Group the entries by the slug with `-` replaced by `_`; take for each group its last entry whose gate is 4 (compare as an integer); skip the group when that entry is a revocation (`status` is `REVOKED`, or its `approved` text begins with `REVOKED`), when `has_landed` is true, or when the group equals that of `exclude`. Return, sorted, the slug as spelled in that last entry.
- **New contract — `evaluate(primary_root, epic) -> Evaluation`**: errors, each giving `status` `stop` with `error` set: `CharterError` from `load_charter(primary_root)` (`error` is the message); a jsonl ledger file that exists and cannot be read (`gate ledger: <reason>`) or holds a non-blank line that is not a JSON object (`gate ledger: line <n> is not a JSON object`, lines counted from 1); a release file that holds such a line (`releases: line <n> is not a JSON object`); a jsonl entry whose `epic` is not a non-empty string or whose `gate` is neither an `int` other than a `bool` nor a string of ASCII digits (`gate.isascii() and gate.isdigit()`) (`gate ledger: line <n> lacks a valid epic or gate`); a Markdown ledger whose number of data rows (lines that start with `|`, other than the header row and the separator row) differs from the number of entries `parse_gate_ledger_markdown` returns, or one of whose entries has an empty `epic` (`gate ledger: GATE_LEDGER.md holds a row that cannot be read`), because that parser drops a row it cannot read (`resume_context.py` L424-L436) and accepts an empty epic cell (L439). Otherwise `limit` is the charter's value or 3, `tier` the charter's tier or `none`, `n = len(awaiting)`. `n < limit`: `ok`. Otherwise strict is `tier == "client-production" or is_full_auto_armed(primary_root, epic)`; not strict: `warn`; strict with a matching release: `warn` and `released` true; strict without one: `stop`. A release matches when its `epic` equals `epic` and the current awaiting list is a subset of its `awaiting` list, every slug compared with `-` replaced by `_`. `released` is true whenever `n >= limit` and a matching release exists, strict or not, so a release recorded while Full Auto Mode was disarmed prints `release=recorded` and still holds once it is armed again.
- **New contract — `main`**: when `git rev-parse --show-toplevel` fails in the working directory, print the error line and `not inside a git repository` on standard error and return 2. With `--release`: missing or blank `--confirm-text` prints `--release requires --confirm-text` on standard error and returns 2 after printing the evaluated line; an evaluation with `error` set prints the error on standard error, records nothing and returns 2; a queue below the limit (`ok`) prints `nothing to release` on standard error, records nothing and returns 2; otherwise, for a full queue whether the status is `stop` or `warn`, append `{"timestamp": <UTC ISO>, "epic": ..., "awaiting": [...], "confirm_text": ...}` as one line to `<primary>/.devtool/state/back_pressure_releases.jsonl` under `file_lock`, evaluate again and print that line. Without `--release`, print the line and return its exit code. Every refusal of `--release` still prints the evaluated line on standard output. The command never writes the ledger or a pending decision.
- **Decision — fixtures**: `pcb_support.queue_repo`, `pcb_support.ledger_entry` and `pcb_support.run_back_pressure`; arm Full Auto with `dtrp_support.arm_full_auto(repo)` (it arms for the epic `demo`). For PCB-FR-07 run the command in an empty directory under `tmp_path`. For the second half of PCB-AR-09 build `queue_repo`, delete its jsonl ledger and write `.devtool/GATE_LEDGER.md` with the header and row format of this repository's own `.devtool/GATE_LEDGER.md` (`| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |`).
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] The line and the exit code match every row of the status table: `ok`, `warn` on a lenient tier, `stop` on `client-production`, `stop` under Full Auto (V2) — exit 0, 25 passed
- [x] The count skips a revoked Gate 4, a landed epic and the epic being opened, keeps an epic with no HLD, matches a hyphenated slug to its underscore directory, and reads a Status written as `**Status:**` with a backticked value (V2) — exit 0, 25 passed
- [x] Without a charter the limit is 3 and the tier `none`; without a ledger the count is 0 (V2) — exit 0, 25 passed
- [x] A release is recorded with Role 1.0's words, turns that stop into `warn release=recorded`, matches under either slug spelling, and stops matching when another epic joins the queue (V2) — exit 0, 25 passed
- [x] A release is refused when the queue is below the limit, when `--confirm-text` is missing and when the charter is invalid; a release for a full queue is recorded while Full Auto Mode is disarmed and still matches once it is armed (V2) — exit 0, 25 passed
- [x] An invalid charter, a malformed ledger line, a malformed release line, a ledger entry without a valid epic or gate, an unreadable Markdown row and a directory outside git each print the stop line and exit 2; a Markdown ledger row that the jsonl file lacks is counted (V2) — exit 0, 25 passed
- [x] The command writes neither ledger file nor a pending decision, also when only the Markdown ledger exists; a revocation under the other slug spelling is honoured; `d3nexus back-pressure` is mapped (V2) — exit 0, 25 passed
- [x] The ledger, Full Auto and wrapper suites pass unchanged (V3) — exit 0, 105 passed
- [x] Lint, format and type checks pass on the two Python files, and lint and format checks on the wrapper (V4, V5) — exit 0, ruff + mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 25 passed, build/test-results/pcb-task-06.xml fresh

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Delete `scripts/back_pressure.py` and `tests/test_pcb_back_pressure_integration.py`; revert `bin/d3nexus`.

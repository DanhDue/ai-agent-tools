---
id: "task_03_quota_server"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T17:16:09Z"
completedAt: "2026-12-25T17:16:09Z"
labels: ["feature", "concurrency"]
order: "a03"
review_tier: "full"
---

# Task 03: Stop Only the Quota Server

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

`check-quota --stop` ends every process that has a connection to the port, and so it also ended the browser that showed the page (Unit 4 of the spec). A stale pid file can point at an unrelated program.

1. **Find**: the server is the process that listens on the port and whose command line names `agy_quota`.
2. **Stop**: SIGTERM, a short wait, then SIGKILL. Right before each signal the process must still be the quota server that listens.
3. **Say so**: when nobody can tell who listens, nothing is stopped.

## Files

Allowed files:
- `scripts/agy_quota.py`
- `tests/test_rvi_quota_server_integration.py` (new)
- `tests/test_agy_quota.py` (amend) — `test_get_server_pid_reads_valid_pid` relied on a pid file alone; it now also replaces `_server_listeners`, which gives start times by process number
- `tests/test_check_quota_dynamic_provider_tiers.py` (amend) — one test restarts the server and now replaces `get_server_pid`, which asks the system

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `tests/rvi_support.py` (new)
- `skills/check-tasks/resources/scripts/tasks_server.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Only a listening socket identifies a server. `lsof -ti :<port>` also lists clients.
- The server moves to one of the next nine ports when its port is taken. A process from the pid file therefore also counts when it listens there (`[SE-09]`).
- The process number and the start time are checked again before each signal, because the system may have given the number to another process.
- `tasks_server.py` has functions of the same name. They ask the server for its own process number and do not have this defect.
- The texts of this command are Vietnamese today, so the new ones are as well.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_quota.py`: two new functions beside `get_server_pid` (`L6355-L6374`) and `stop_server` (`L6390-L6429`); `is_server_alive` (`L6347-L6352`) and `_is_protected_quota_pid` (`L6377-L6387`) do not change.
  - `tests/test_agy_quota.py`: `test_get_server_pid_reads_valid_pid` (`L66-L75`).
  - `tests/test_check_quota_dynamic_provider_tiers.py`: `test_types_file_declares_account_meta_and_daemon_mtime_sync` (`L1124-L1297`).
- **Downstream Callers**: `get_server_pid` and `stop_server` are called only in `scripts/agy_quota.py` (`--stop`, `--restart`, the status output). Suites that name them: `tests/test_agy_quota.py` and `tests/test_check_quota_dynamic_provider_tiers.py`; the other suites of the row V3 cover the rest of the file. Suites that run the changed code: `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_kiro_quota.py`, `tests/test_claude_quota.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_cqra_quota_ui.py`, `tests/test_aeh_dashboard_state_integration.py`, `tests/test_rsdh_quota_modal_stack.py`, `tests/test_asdl_check_document_and_quota_reload_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-03, RVI-EC-05, RVI-ST-04, RVI-AR-03, RVI-FR-04

```gherkin
Scenario: [RVI-HP-03] [Tier C - Integration] stopping the quota server leaves its clients alone
Given the quota server and another process that holds an open connection to it
When "stop_server" runs for its port
Then it returns True, the server has ended, and the other process still runs

Scenario: [RVI-EC-05] [Tier C - Integration] a stale pid file does not point at another program
Given a pid file with the number of a running program that does not listen on the port, and nobody who listens there
When "get_server_pid" and "stop_server" run for that port
Then the first returns None, the second returns False, and the program still runs and got no signal

Scenario: [RVI-ST-04] [Tier C - Integration] a server that ignores the polite signal is ended, and a taken-over port is not touched
Given the quota server in a version that ignores SIGTERM, a version that ends on SIGTERM while another program takes over the port at once, a version that ends by itself during the protection check while another program takes over the port, and a version that ignores SIGTERM and whose process number belongs to a newer quota server from the protection check on, or from the first signal on
When "stop_server" runs for each
Then the first server has ended and the answer is True; in the next two cases the answer is True, the other program still runs and got no signal, and in the third "stop_server" sent no signal at all; and in the last two the newer quota server still runs, and after the change of the process it got no signal

Scenario: [RVI-AR-03] [Tier C - Integration] a protected process is never stopped
Given the quota server on the port, and a protection check that names its process
When "stop_server" runs
Then it returns False, prints the process number with "không dừng", and the server still runs

Scenario: [RVI-FR-04] [Tier C - Integration] the server is not stopped when nobody can say who listens
Given a stub "lsof" that prints nothing and exits 1, a "PATH" without "lsof", and a stub "lsof" that runs longer than the limit, each beside a running quota server
When "stop_server" runs in each case
Then the first prints that the server does not run, the other two print "không dừng gì", all three return False, and the server still runs
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_quota_server_integration.py::test_rvi_hp_03_stopping_the_quota_server_leaves_its_clients_alone` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_quota_server_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_kiro_quota.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_cqra_quota_ui.py tests/test_aeh_dashboard_state_integration.py tests/test_rsdh_quota_modal_stack.py tests/test_asdl_check_document_and_quota_reload_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/agy_quota.py tests/test_rvi_quota_server_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py && ruff format --check tests/test_rvi_quota_server_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py && mypy --ignore-missing-imports --follow-imports=silent scripts/agy_quota.py tests/test_rvi_quota_server_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-03.xml tests/test_rvi_quota_server_integration.py` | exit 0; results build/test-results/rvi-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_server_listeners(ports: str) -> dict[int, str] | None`)**: the start time of each quota server that listens, by process number. It runs `lsof -nP -iTCP:<ports> -sTCP:LISTEN -t` with a limit of 5 seconds. `ports` is one port or a range such as `8765-8774`. For each process number it reads `ps -ww -p <pid> -o lstart=,command=` with `LC_ALL=C` and `TZ=UTC0`, and keeps the ones whose command line contains `agy_quota`. The first five words are the start time, the rest is the command line. Exit code `1` without text on stderr means that nobody listens. Another exit code, exit code `1` with text on stderr, a missing program or a passed limit give `None`.
- **New contract (`get_server_pid(port=8765) -> int | None`)**: the first listener on the port; else the number in `PID_FILE` when it is greater than `1` and listens on one of the ports `port` to `port + 9`; else `None`. It sends no signal and does not delete the file.
- **New contract (`_still_serves(pid, started, port) -> bool`)**: the process is among the listeners on `port` to `port + 9` and has the start time `started`. It is called right before each signal. A process number that the system has given to another process does not pass, also when that process is a new quota server on the same port.
- **New contract (`stop_server(port=8765) -> bool`)**, in this order: `_server_listeners(str(port))` is `None`: print `Không xác định được tiến trình nào đang lắng nghe cổng <port> (lsof thiếu hoặc không trả lời); không dừng gì.` and return `False`. No server: delete `PID_FILE`, print the existing line `Quota Web Server hiện không chạy trên cổng <port>.` and return `False`. `_is_protected_quota_pid(pid)`: print `PID <pid> là tiến trình được bảo vệ; không dừng.` and return `False`. The start time is read before this check. Then `_still_serves`: when it is false, the server has ended by itself, and no signal is sent. Then SIGTERM, up to 25 checks of `_still_serves` with 0.1 seconds between them, and SIGKILL when it still serves. `ProcessLookupError` counts as ended. Another `OSError`, or a process that still serves at the end, prints a line with the process number and returns `False`. Otherwise delete `PID_FILE`, print the existing success line and return `True`.
- **New contract (tests)**: the server is a small Python file named `agy_quota.py` in the temporary folder that listens on a free port. `PID_FILE` is replaced by a path below `tmp_path` in every test. No test uses the port `8765`. In the last case of `RVI-ST-04` a replacement for `_is_protected_quota_pid` ends the server and answers `False`, and a replacement for `os.kill` records the signals that are sent after the server has ended (`Popen.kill` uses `os.kill` as well). For the reused number, a replacement for `_server_listeners` gives the running server a later start time, once from the protection check on and once from the first signal on. The program that takes over the port has another name, waits until it can bind the port, and records signals in a file.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_03_...`) and in its docstring (`[RVI-HP-03] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A client with an open connection survives, and the server has ended (V2) — exit 0, 12 passed (HP-03 on the port and on a later port)
- [x] A stale pid file points at nobody, and its program gets no signal (V2) — exit 0, EC-05 passed
- [x] A server that ignores SIGTERM is ended; a program that takes over the port is not touched (V2) — exit 0, 5 ST-04 cases passed
- [x] A protected process is not stopped (V2) — exit 0, AR-03 passed
- [x] Without an answer of `lsof` nothing is stopped, and the text says so (V2) — exit 0, 3 FR-04 cases passed
- [x] The suites of the quota code pass (V3) — exit 0, 9 suites, 151 passed
- [x] The static checks pass on the files of this task (V4) — exit 0, ruff check, ruff format and mypy clean
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-03.xml` (V5) — exit 0, 12 passed, 0 failed, report fresh

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/reviewer_isolation/task_01_host_isolation.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

---
id: "task_02_keychain_rotate_command"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-23T21:22:49Z"
completedAt: "2026-12-23T21:22:49Z"
labels: ["feature", "security"]
order: "a02"
review_tier: "full"
---

# Task 02: The keychain-rotate Command

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Add `d3nexus keychain-rotate` (Unit 1 of the spec, second half). The old password is in the public history, so each machine needs a new one:

1. **Dry run by default**: without `--apply` the command counts the profile keychains and changes nothing.
2. **`--apply`**: asks twice for the new password, changes every profile keychain, and replaces the private file only when no keychain failed.
3. **Safe to run again**: a keychain that already has the new password counts as already rotated, so a second run completes a partial one.
4. **No agent runs `--apply`**: the tests record every command; Role 1.0 runs the real command after the epic lands.

## Files

Allowed files:
- `scripts/keychain_rotate.py` (new)
- `bin/d3nexus`
- `tests/test_aeh_keychain_rotate_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/keychain_secret.py`
- `tests/test_kfhm_e2e_acceptance_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The command reads the current password through `keychain_secret.read_keychain_pass()` and finds the home folder through `keychain_secret.real_home()`, so it follows the same sources as every unlock.
- The temporary file is created with `os.open(..., 0o600)` before the password is written, so no moment exists at which another user can read it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`. The worker never runs `scripts/keychain_rotate.py --apply` outside the tests, and never against a real keychain.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `bin/d3nexus`: the `SUBCOMMANDS` table (`L13-L51`); the new entry goes after the entry of the integrate command and before the entry of the lifecycle runner.
- **Downstream Callers**: `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_ocl_addressed_table_and_close_epic_integration.py`, `tests/test_lfwh_e2e_acceptance.py` and `tests/test_vint_prove_reuse_and_faults_integration.py` read `SUBCOMMANDS`; the first three assert its alphabetical order.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-02, AEH-EC-02, AEH-ST-02, AEH-AR-02, AEH-FR-02

```gherkin
Scenario: [AEH-HP-02] [Tier C - Integration] keychain-rotate --apply changes every profile keychain and then replaces the password file
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass" and three regular files "antigravity_homes/<name>/Library/Keychains/<name>.keychain-db" for the names "prof_a", "prof_b" and "prof_c", the terminal prompt is replaced by a function that returns "new-pass" twice, and "security" is recorded with exit code 0
When "keychain_rotate.main(['--apply'])" runs
Then it returns 0, exactly three commands are recorded and each holds "set-keychain-password", the old value after "-o", the new value after "-p" and one of the three keychain paths, stdout contains the line "rotated=3 already=0 failed=0" and a line that starts with "updated ", the file ".d3nexus/keychain_pass" holds "new-pass" followed by a newline and has mode 600, and neither "old-pass" nor "new-pass" occurs in stdout or stderr

Scenario: [AEH-EC-02] [Tier C - Integration] keychain-rotate without --apply counts regular keychain files only and changes nothing
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass", two regular profile keychain files, one profile whose keychain path is a symbolic link and one whose keychain path is a folder, "security" is recorded, and the terminal prompt is replaced by a function that fails the test when called
When "keychain_rotate.main([])" runs
Then it returns 0, stdout contains the line "would rotate 2 profile keychains (dry run; pass --apply to change them)", no command is recorded, and ".d3nexus/keychain_pass" still holds "old-pass"

Scenario: [AEH-ST-02] [Tier C - Integration] a rotation that stops half-way keeps the file and a second run completes it
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass" and the two profile keychains "prof_a" and "prof_b", the terminal prompt returns "new-pass", and in a first run "security" is recorded so that "set-keychain-password" exits 0 for "prof_a" and 1 for "prof_b" and "unlock-keychain" exits 1, while in a second run "set-keychain-password" exits 1 for "prof_a" and 0 for "prof_b" and "unlock-keychain" exits 0
When "keychain_rotate.main(['--apply'])" runs twice
Then the first run returns 1, prints "rotated=1 already=0 failed=1" and a line that starts with "kept ", and leaves "old-pass" in the file; the second run returns 0, prints "rotated=1 already=1 failed=0" and leaves "new-pass" in the file

Scenario: [AEH-AR-02] [Tier C - Integration] the rotation command is registered and creates its temporary file private before it writes
Given "bin/d3nexus" of the repository, and the fixture of AEH-HP-02 with "os.open" wrapped so that each call is stored
When the "SUBCOMMANDS" table is read and "keychain_rotate.main(['--apply', '--verbose'])" runs
Then "SUBCOMMANDS['keychain-rotate']" equals "scripts/keychain_rotate.py", the keys of the table are in alphabetical order, every stored "os.open" call for a path under ".d3nexus" that creates a file passes the mode 0o600, stdout holds one line "rotated <name>.keychain-db" for each of the three profiles, and neither password occurs in stdout or stderr

Scenario: [AEH-FR-02] [Tier C - Integration] keychain-rotate refuses a missing current password and three kinds of bad new password
Given the temporary home with two profile keychains, "security" recorded, and four cases: no ".d3nexus/keychain_pass" and "AGY_KEYCHAIN_PASS" unset; the file holds "old-pass" and the prompt returns "new-pass" then "other-pass"; the prompt returns the empty string twice; the prompt returns "old-pass" twice
When "keychain_rotate.main(['--apply'])" runs in each case
Then every run returns 2 and records no command, stderr contains "error: no current keychain password" in the first case, "error: the new passwords do not match" in the second, "error: the new password is empty" in the third and "error: the new password equals the current one" in the fourth, and the file is unchanged in the last three cases
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_rotate_integration.py::test_aeh_hp_02_apply_rotates_every_keychain_then_replaces_the_file` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_rotate_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_e2e_acceptance_integration.py::test_kfhm_hp_07_d3nexus_obs_next_id_cli_docs_and_section52 tests/test_lfwh_e2e_acceptance.py::test_lfwh_hp_06_d3nexus_cli_dispatches_charter_doctor_tune_and_registers_section_51 tests/test_vint_prove_reuse_and_faults_integration.py::test_vint_cli_subcommands_stay_in_alphabetical_order tests/test_ocl_addressed_table_and_close_epic_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/keychain_rotate.py tests/test_aeh_keychain_rotate_integration.py && ruff format --check scripts/keychain_rotate.py tests/test_aeh_keychain_rotate_integration.py && mypy scripts/keychain_rotate.py tests/test_aeh_keychain_rotate_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-02.xml tests/test_aeh_keychain_rotate_integration.py` | exit 0; results build/test-results/aeh-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bin/d3nexus:13-51`)**: add `"keychain-rotate": "scripts/keychain_rotate.py",` directly after the entry of the integrate command, which keeps the keys in alphabetical order. No entry of `SUBCOMMAND_PREFIX_ARGS` is added.
- **New contract (`scripts/keychain_rotate.py`)**: standard library and `keychain_secret` only (the script's own folder is on `sys.path` when it runs as a script).
  - `prompt_password(label: str) -> str` returns `getpass.getpass(label)`. Tests replace this function.
  - `main(argv: list[str] | None = None) -> int` parses `--apply` and `--verbose` with `argparse`; the file ends with `sys.exit(main())` under the usual guard.
  - The current password is `keychain_secret.read_keychain_pass()`. When it is empty, the command writes `error: no current keychain password` to stderr and returns `2`, in both modes and before any prompt.
  - The profile keychains are the paths `<real home>/antigravity_homes/<name>/Library/Keychains/<name>.keychain-db` that are regular files and not links, in the sorted order of `<name>`.
  - Without `--apply`: prints `would rotate <n> profile keychains (dry run; pass --apply to change them)`, calls no prompt and no command, returns `0`.
  - With `--apply`: calls `prompt_password` twice. The checks run in this order and each returns `2` before any command: the two values differ (`error: the new passwords do not match`), the value is empty (`error: the new password is empty`), the value equals the current password (`error: the new password equals the current one`). The messages go to stderr.
  - For each keychain: `subprocess.run(["security", "set-keychain-password", "-o", current, "-p", new, path], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)`. Exit `0` counts as rotated. Otherwise `subprocess.run(["security", "unlock-keychain", "-p", new, path], ...)` with exit `0` counts as already rotated, and anything else, including `OSError` and a timeout, as failed.
  - Then it prints `rotated=<a> already=<b> failed=<c>`. With `c == 0` it writes `<new>` and a newline to a temporary file in the folder of `keychain_secret.keychain_pass_path()` (the folder is created with mode `0o700` when missing), which it creates with `os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)`, moves it over the password file with `os.replace`, prints `updated <path>` and returns `0`. When `AGY_KEYCHAIN_PASS` is set and not empty it also prints `note: AGY_KEYCHAIN_PASS is set and still holds the old value; update or unset it`. With `c > 0` it prints `kept <path> (<c> keychains still on the old password)` and returns `1`; the file is not touched.
  - `--verbose` with `--apply` adds one line `rotated <name>.keychain-db`, `already <name>.keychain-db` or `failed <name>.keychain-db` for each keychain. No line of stdout or stderr holds the current or the new password.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). The suite replaces `keychain_rotate.prompt_password` and `subprocess.run`; a recording function decides the exit code from the sub-command and the keychain path of each command. `AEH-AR-02` wraps `os.open` so that each call is stored and then passed on, and reads `SUBCOMMANDS` by loading `bin/d3nexus` from its path. The suite removes `AGY_KEYCHAIN_PASS`, which `tests/conftest.py` sets, wherever the scenario takes the current password from the file.

## Definition of Done

- [x] `d3nexus keychain-rotate` without `--apply` prints the count of regular keychain files and runs no command and no prompt (V2) — V2 exit 0, 5 passed (AEH-EC-02)
- [x] `--apply` rotates every keychain, replaces the private file through a temporary file created with mode `0o600`, and prints neither password (V2) — V2 exit 0, 5 passed (AEH-HP-02, AEH-AR-02)
- [x] A partial run keeps the file and returns `1`; a second run completes it and returns `0` (V2) — V2 exit 0, 5 passed (AEH-ST-02)
- [x] A missing current password and the three kinds of bad new password return `2` before any command (V2) — V2 exit 0, 5 passed (AEH-FR-02)
- [x] The command is registered and `SUBCOMMANDS` stays in alphabetical order (V2, V3) — V2 exit 0, 5 passed; V3 exit 0, 47 passed
- [x] `ruff check`, `ruff format --check` and `mypy` pass on the Python files of this task (V4) — V4 exit 0, ruff check and format clean, mypy no issues in 2 files
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-02.xml` (V5) — V5 exit 0, 5 passed, report written
- [ ] Role 1.0 runs `d3nexus keychain-rotate` and then `d3nexus keychain-rotate --apply` in a terminal on each machine after the epic lands (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/account_exposure_hardening/task_01_keychain_secret_and_unlock_call_sites.md)

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

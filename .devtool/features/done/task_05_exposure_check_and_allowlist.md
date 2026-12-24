---
id: "task_05_exposure_check_and_allowlist"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-24T01:24:11Z"
completedAt: "2026-12-24T01:24:11Z"
labels: ["feature", "security"]
order: "a05"
review_tier: "full"
---

# Task 05: The Exposure Check and Its Allowlist

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Add the check that keeps host data out of tracked files (Unit 4 of the spec, observation `#2511`):

1. **`d3nexus check-exposure`**: reads every tracked text file and reports three rules. E1: an address-shaped token that is not on the allowlist. E2: a literal keychain password in one of four spellings. E3: a count of tracked files that name a host profile folder, as a warning.
2. **Nothing sensitive in the output**: a finding is `path:line rule`; the matched text and the profile names are never printed, and findings in documents in Vietnamese are one count unless `--mirrors` is given.
3. **The kit passes its own check**: after Tasks 01, 03 and 04 the repository has no finding; one line of an older spec is reworded (`[SE-07]`).

## Files

Allowed files:
- `scripts/check_exposure.py` (new)
- `scripts/exposure_allowlist.json` (new)
- `bin/d3nexus`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md`
- `tests/test_aeh_check_exposure_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/keychain_secret.py`
- `tests/test_kfhm_e2e_acceptance_integration.py`
- `skills/security-audit/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The check is a standard-library script that reads `git ls-files -z`, so it sees exactly what a push would publish.
- The kit's own scan is the scenario `AEH-AR-05`. Task 06 registers this suite in Section `"63"` of `scripts/verify.sh`, so every gate and the release run it (`[SE-02]`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`. While the check is developed, run it with its normal output only; do not add a debug mode that prints a match.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `bin/d3nexus`: the `SUBCOMMANDS` table (`L13-L52`); the new entry goes between `check-doc` and `check-impact`.
  - `.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md`: the line that writes a constant name as a bare word after `-p` (`L32`).
- **Downstream Callers**: `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_ocl_addressed_table_and_close_epic_integration.py`, `tests/test_lfwh_e2e_acceptance.py` and `tests/test_vint_prove_reuse_and_faults_integration.py` read `SUBCOMMANDS`; the first three assert its alphabetical order.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-05, AEH-EC-05, AEH-ST-05, AEH-AR-05, AEH-FR-05

```gherkin
Scenario: [AEH-HP-05] [Tier C - Integration] check-exposure accepts a repository whose address-shaped tokens are all on the allowlist
Given a temporary git repository with three tracked text files that hold the tokens "user@example.com", "a@b.example", "admin:pw@db.internal" and "n@pytest.mark.skip", and the allowlist file of the kit
When "scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json" runs
Then the command exits 0 and the last line of stdout is "check-exposure: ok (3 files)"

Scenario: [AEH-EC-05] [Tier C - Integration] rule E2 flags a literal password in four spellings and nothing else
Given a temporary git repository with one tracked file that holds, one after another, seven samples that must be flagged (a shell command of "security unlock-keychain" with a quoted literal after "-p" and a keychain path after it, a shell command of "security set-keychain-password" with an unquoted literal after "-o" and a dollar variable after "-p", a Python list that names "create-keychain" and gives a string literal after "-p" on a later line, three assignments of a non-empty quoted literal to the names "KC_PASS", "kc_pass" and "AGY_KEYCHAIN_PASS", and a call of "os.environ.get" with the key "AGY_KEYCHAIN_PASS" and a non-empty quoted literal as its second argument) and eight samples that must not be flagged (a shell command that passes a dollar variable after "-p", one that passes a placeholder in angle brackets, a Python list that passes a variable name after "-p", a "mkdir -p" list with a string literal, an assignment from "os.environ.get" with one argument, a call of "os.getenv" with the key "AGY_KEYCHAIN_PASS" and a variable name as its second argument, an assignment to the name "keychain_pass_path", and an assignment of an empty literal to "kc_pass")
When "scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json" runs
Then the command exits 1, stdout holds exactly seven lines of the form "<file>:<line> E2" whose line numbers are the lines on which the seven flagged samples have their "-p", their "-o", their assignment or their call, and no flagged sample text occurs in stdout or stderr

Scenario: [AEH-ST-05] [Tier C - Integration] a profile name is a warning, an account address is a failure, and the fix clears it
Given the temporary home holds the folders "antigravity_homes/alphaprofile" and "antigravity_homes/beta", and a temporary git repository with two tracked files that contain the word "alphaprofile" and one that contains the word "beta"
When "scripts/check_exposure.py" runs on the repository, then again after a tracked file gained an address on the domain "gmail.com" on its third line, then again after that address was replaced by "user@example.com"
Then the first run exits 0 and prints the line "WARN E3 2 tracked files name a host profile directory", the second run exits 1 and prints one line of the form "<file>:3 E1", the third run exits 0, and neither "alphaprofile" nor the address on "gmail.com" occurs in the output of any run

Scenario: [AEH-AR-05] [Tier C - Integration] the kit passes its own check, the command is registered and the allowlist holds the agreed entries
Given the repository of the kit, "bin/d3nexus" and "scripts/exposure_allowlist.json"
When "scripts/check_exposure.py" runs on the repository, the "SUBCOMMANDS" table is read and the allowlist is parsed
Then the command exits 0 and its last stdout line starts with "check-exposure: ok", "SUBCOMMANDS['check-exposure']" equals "scripts/check_exposure.py", and the allowlist is the mapping with "version" 1, "domains" equal to ["example.com", "example.net", "example.org"], "suffixes" equal to [".example", ".internal", ".invalid", ".local", ".localhost", ".test"] and "exact" equal to ["abc123@o1.ingest.sentry.io", "n@pytest.mark.skip", "n@router.post"]

Scenario: [AEH-FR-05] [Tier C - Integration] check-exposure stops on a missing or broken allowlist and outside a git repository, skips binary files and names no Vietnamese document unless asked
Given a temporary git repository with a tracked binary file that holds a NUL byte and an address on the domain "gmail.com", and a tracked file "notes.vi.md" whose first line holds an address on the domain "gmail.com"
When "scripts/check_exposure.py" runs with "--allowlist" set to a path that does not exist, then to a file that holds "{not json", then with the allowlist of the kit and "--root" set to a folder that is not a git repository, then on the repository with the allowlist of the kit, and then once more with "--mirrors"
Then the first three runs exit 2 and stderr starts with "error: allowlist" in the first two and with "error: not a git repository" in the third, the fourth run exits 1 and prints "1 findings in Vietnamese documents (run with --mirrors to list)" and no line that contains "notes.vi.md" or the name of the binary file, and the fifth run exits 1 and prints the line "notes.vi.md:1 E1"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_check_exposure_integration.py::test_aeh_hp_05_allowlisted_tokens_pass` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_check_exposure_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 scripts/check_exposure.py` | exit 0; contains "check-exposure: ok" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_e2e_acceptance_integration.py::test_kfhm_hp_07_d3nexus_obs_next_id_cli_docs_and_section52 tests/test_lfwh_e2e_acceptance.py::test_lfwh_hp_06_d3nexus_cli_dispatches_charter_doctor_tune_and_registers_section_51 tests/test_vint_prove_reuse_and_faults_integration.py::test_vint_cli_subcommands_stay_in_alphabetical_order tests/test_ocl_addressed_table_and_close_epic_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py .devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md && python3 -m json.tool scripts/exposure_allowlist.json && ruff check scripts/check_exposure.py tests/test_aeh_check_exposure_integration.py && ruff format --check scripts/check_exposure.py tests/test_aeh_check_exposure_integration.py && mypy scripts/check_exposure.py tests/test_aeh_check_exposure_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-05.xml tests/test_aeh_check_exposure_integration.py` | exit 0; results build/test-results/aeh-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bin/d3nexus:13-52`)**: add `"check-exposure": "scripts/check_exposure.py",` between the entries `check-doc` and `check-impact`.
- **New contract (`scripts/exposure_allowlist.json`)**: exactly `{"version": 1, "domains": ["example.com", "example.net", "example.org"], "suffixes": [".example", ".internal", ".invalid", ".local", ".localhost", ".test"], "exact": ["abc123@o1.ingest.sentry.io", "n@pytest.mark.skip", "n@router.post"]}`, written with an indent of two.
- **New contract (`scripts/check_exposure.py`, command line)**: `main(argv: list[str] | None = None) -> int` with `--root <dir>` (default: the current directory), `--allowlist <file>` (default: `exposure_allowlist.json` beside the script) and `--mirrors`.
  - The allowlist is read first. A missing file, a file that is no JSON object, a `version` other than `1`, or a key of `domains`, `suffixes` and `exact` that is not a list of strings writes `error: allowlist <path>: <reason>` to stderr and returns `2`.
  - The files are the output of `git -C <root> ls-files -z`. When that command fails, the script writes `error: not a git repository: <root>` to stderr and returns `2`.
  - A file whose first 8000 bytes hold a NUL byte, and a file that cannot be read, is skipped. The others are decoded as UTF-8 with replacement and counted as scanned.
- **New contract (rule E1)**: the pattern `[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})`. A match is a finding unless its lower-cased text is in `exact`, its lower-cased domain is in `domains`, or that domain ends with one of `suffixes`. The line is the line of the match.
- **New contract (rule E2)**: `SUB` stands for one of `unlock-keychain`, `create-keychain` and `set-keychain-password`.
  - (a) Shell form, within one line: the word `security`, white space, `SUB`, any text, white space, `-p` or `-o`, white space, a value, white space and one more non-space character. The value is a quoted string that is not empty and holds none of `$`, `<` and `{`, or a bare word of the characters `A-Z a-z 0-9 _ @ # % ^ & * + = . , : ! -` that does not start with `-`.
  - (b) List form, across lines: a quoted `SUB`, then at most 300 characters without `]`, then a quoted `-p` or `-o`, a comma and a string literal that is not empty. The line is the line of the quoted `-p` or `-o`.
  - (c) Assignment: a name that ends with `kc_pass` or `keychain_pass` in any case, a single `=` that is not part of `==`, and a quoted literal that is not empty and does not start with `$`, `<` or `{`.
  - (d) Lookup default: the text `os.environ.get(` or `os.getenv(`, a quoted name that ends with `kc_pass` or `keychain_pass` in any case, a comma, and a quoted literal that is not empty and does not start with `$`, `<` or `{`. A call with one argument and a call whose second argument is a name are no findings. The line is the line of the call (`[SE-10]`).
- The four spellings (a), (b), (c), (d) are the whole of rule E2; the HLD records as LCD-3 the assumption that they cover every way a password enters a tracked file. A finding of the self-scan on a line that holds no password is a stop-and-report condition, not a reason to widen or narrow a spelling.
- **New contract (rule E3)**: the folder names under `Path(keychain_secret.real_home()) / "antigravity_homes"` that have five or more characters and are not `default`. The number of scanned files that hold one of them as a whole word (`\b` on both sides) is `n`. When the folder exists and `n > 0`, the script prints `WARN E3 <n> tracked files name a host profile directory`. The rule never changes the exit code and prints no name and no path.
- **New contract (output and exit code)**: one line `<path>:<line> <rule>` for each finding of E1 and E2, sorted by path, line and rule, on stdout. Findings in files whose name ends with `.vi.md` are left out of that list and reported as the one line `<k> findings in Vietnamese documents (run with --mirrors to list)`, unless `--mirrors` is given. Then the E3 line, if any. The last line is `check-exposure: ok (<scanned> files)` when E1 and E2 have no finding, else `check-exposure: <total> findings`. The script returns `0` in the first case and `1` in the second. It never prints the text of a match.
- **Source (`.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md:32`)**: the sentence is reworded so that it names the unlock with `-p` and the constant in words (for example "unlocks the keychain with the value of the constant `KC_PASS` passed after `-p`") and holds no command line that rule E2 (a) matches. The meaning of the sentence is unchanged.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). The suite runs the script as a subprocess of `sys.executable` with `REAL_HOME` and `HOME` in its environment. A temporary git repository is made with `git init`, `git add` and a commit under `tmp_path` (`user.name` and `user.email` are set to fixtures on `example.com` with `git -c`). Every sample that a rule must flag, and every address on a domain that is not reserved, is built from parts at run time (for example `"@".join(["someone", "gm" + "ail.com"])`), so this test file passes the check itself. `AEH-AR-05` runs the script with the repository of the kit as its current directory.

## Definition of Done

- [x] `d3nexus check-exposure` reports E1, E2 and E3 as specified, prints `path:line rule` only, and exits `0`, `1` or `2` as specified (V2) — V2 exit 0, 5 passed
- [x] Rule E2 flags the seven samples and none of the eight that must pass (V2) — V2 exit 0, `test_aeh_ec_05` passed
- [x] A missing or broken allowlist and a folder that is no git repository stop the check with exit `2`; documents in Vietnamese are a count unless `--mirrors` is given (V2) — V2 exit 0, `test_aeh_fr_05` passed
- [x] The repository of the kit passes the check, and the command is registered in alphabetical order (V2, V3, V4) — V3 exit 0 `check-exposure: ok`, V4 exit 0 passed
- [x] The document check, `ruff check`, `ruff format --check` and `mypy` pass on the files of this task (V5) — V5 exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-05.xml` (V6) — V6 exit 0, 5 passed

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/account_exposure_hardening/task_02_keychain_rotate_command.md), [Task 04](../../epic/account_exposure_hardening/task_04_addresses_at_head_and_host_email.md)

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

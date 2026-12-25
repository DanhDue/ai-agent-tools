---
id: "task_01_base_gate"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T05:08:50Z"
completedAt: "2026-12-25T05:08:50Z"
labels: ["feature", "architecture"]
order: "a01"
review_tier: "full"
---

# Task 01: Base Gate Script

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

Nobody learns that the base branch is red until an epic is about to be certified (Unit 1 of the spec). This task adds the script that runs, shows and stores the result of the final profile on the base code:

1. **Run**: `d3nexus base-gate run` runs the `epic` profile once for a state of the code, lists every red check and keeps the result for seven days. `--force` runs it again.
2. **Show**: `d3nexus base-gate show` prints the stored state without running a check.
3. **Store**: `d3nexus base-gate store` keeps a certified receipt as the result of the landed base (used by `task_06`).
4. **Owners**: with `--epic-dir`, a red check needs the HLD line `Base gate owner: <provider>:<capability> -> task_NN` that names a task of the epic.

Worktrees share the store. Runs of one code state therefore go one after another, and the second one takes the result of the first (`[SE-10]`).

The result is an early warning (`LCD-1`). Nothing in this task lets a gate accept it as evidence.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/base_gate.py` (new)
- `bin/d3nexus`
- `tests/gpr_support.py` (new)
- `tests/test_gpr_base_gate_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/_capability_cache.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The script reuses the helpers of `verify_polyglot_registry.py` for git, JSON and the base branch, and starts that file as a child process for the checks. It copies none of that logic.
- Helpers used and not changed, all in `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `_load_capability_cache` (`L215-L225`), `_read_json_safe` (`L290-L299`), `_atomic_write_bytes` (`L302-L319`), `_atomic_write_json` (`L322-L324`), `_resolve_repo_root` (`L989-L997`), `compute_code_tree_fingerprint` (`L1170-L1202`), `_git_ref_commit` (`L1272-L1276`), `_resolve_and_verify_base_ref` (`L1390-L1406`), `_check_clean_working_tree` (`L1549-L1583`), `_read_receipt` (`L3766-L3772`).
- The key leaves out `.devtool/`, so the design commits of an epic do not change it. The result also depends on the kit, so a file of another kit version counts as unknown.
- The lock is one `fcntl.flock` file per code state, as in `_capability_cache.py` (`L267-L276`). The kernel releases it when the process ends, so an interrupted run leaves nothing to clean up. Readers do not take it: a result file is replaced in one step.
- The quality runner writes and deletes the receipt of the checkout. The script therefore restores the bytes that were there before.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/quality_check/resources/scripts/base_gate.py`: new file.
  - `bin/d3nexus`: `SUBCOMMANDS` (`L13-L53`, one entry after `"back-pressure"` at `L16`).
- **Downstream Callers**: none yet; `task_05` calls `run_gate`, `epic_texts` and `judge`, `task_06` calls `resolve_base`, `read_state`, `judge` and the mode `store`. Suites that start `bin/d3nexus` or read its list of commands: the ones in the rows V3 and V4. Suites that name a changed symbol: `tests/test_aeh_check_exposure_integration.py`, `tests/test_aeh_keychain_rotate_integration.py`, `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_lfwh_e2e_acceptance.py`, `tests/test_ocl_addressed_table_and_close_epic_integration.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-01, GPR-EC-01, GPR-ST-01, GPR-ST-09, GPR-AR-01, GPR-FR-01, GPR-FR-09

```gherkin
Scenario: [GPR-HP-01] [Tier C - Integration] the base is tested once and the result is reused
Given a quality repository whose check "test" appends one line to a counter file and passes
When "base-gate run" runs twice
Then both runs exit 0 and print exactly "BASE_GATE: PASS", the counter file holds one line, and the store holds one JSON file with "verdict" equal to "PASS", an empty "red" list, "source" equal to "run" and "base_sha" equal to the commit of "main"

Scenario: [GPR-EC-01] [Tier C - Integration] a stored result that cannot be trusted counts as unknown
Given a stored PASS whose file the test changes in four cases: "finished_at" eight days ago, "finished_at" one hour in the future, "kit_version" equal to "0.0.1", and the content "not json"
When "base-gate show" runs in each case
Then each run exits 0; the first two print "BASE_GATE: UNKNOWN (the stored result is not from the last 7 days)", the third prints "BASE_GATE: UNKNOWN (stored by kit 0.0.1, the running kit is " with the version of the kit, and the fourth prints "BASE_GATE: UNKNOWN (the stored result is unreadable)"

Scenario: [GPR-ST-01] [Tier C - Integration] a red result stays until the code changes or a forced run replaces it
Given a quality repository whose check "test" fails until a flag file outside the repository exists
When "base-gate run" runs, a commit adds ".devtool/notes.md", "base-gate show" runs, the flag file is created, "base-gate run" runs, "base-gate run --force" runs, a commit changes "src/app.py", and "base-gate show" runs
Then the first three commands exit 1 with the first line "BASE_GATE: RED python:test", the forced run exits 0 with "BASE_GATE: PASS", and the last command exits 0 with "BASE_GATE: UNKNOWN (no stored result for this code)"

Scenario: [GPR-ST-09] [Tier C - Integration] two worktrees with the same code run one after the other
Given a quality repository with a linked git worktree, and a counting check that waits for a flag file and fails from its second run on
When "base-gate run" starts in the repository, a second "base-gate run" starts in the worktree while the check of the first one waits, and the flag file is created; and the same in a new repository with "--force" for the second run
Then in both cases the second prints "base-gate: waiting for a run of the same code" on stderr before the flag file exists, and the first exits 0 with "BASE_GATE: PASS"; without "--force" the second exits 0 with "BASE_GATE: PASS" and the counter holds one line; with it the second exits 1 with the first line "BASE_GATE: RED python:test", the counter holds two lines, and the one stored result has the verdict "RED"

Scenario: [GPR-AR-01] [Tier C - Integration] a base run lists every red check and leaves the receipt and the checkout alone
Given a quality repository whose check "lint" prints "lint boom" and fails, whose check "test" prints thirty rows and "test boom" and fails, and whose receipt holds the bytes '{"status": "PASS"}'
When "base-gate run" runs
Then it exits 1 with the first line "BASE_GATE: RED python:lint, python:test", the receipt holds the same bytes, "git status --porcelain" prints nothing, and the stored file holds at most ten output lines for each check, with "lint boom" for the first and "test boom" for the second

Scenario: [GPR-FR-01] [Tier C - Integration] a base run that cannot judge the base stores nothing
Given a quality repository with a counting check and six cases: "D3NEXUS_HOST_LOAD_MAX" equal to "0.000001" with "D3NEXUS_HOST_LOAD_WAIT" equal to "0"; the epic branch with a changed "src/app.py"; an uncommitted change of "src/app.py" on "main"; a repository without a registry; a stored PASS with an uncommitted change of "src/app.py" and the option "--force"; and a check that itself changes "src/app.py"
When "base-gate run" runs in each case
Then each exits 0, and the check runs in the last case only; stdout starts with "BASE_GATE: UNKNOWN (not evaluated: host_busy", "BASE_GATE: UNKNOWN (nothing was run: HEAD holds code changes that main lacks)", "BASE_GATE: UNKNOWN (nothing was run: uncommitted changes in src/app.py)", "BASE_GATE: NOT_CONFIGURED (.agents/quality/check_quality.json not found)", "BASE_GATE: PASS" and "BASE_GATE: UNKNOWN (not evaluated: after the run, uncommitted changes in src/app.py)"; the fifth leaves the stored result byte-identical and prints "warning: nothing was run: uncommitted changes in src/app.py" on stderr, and the others leave no JSON file in the store

Scenario: [GPR-FR-09] [Tier C - Integration] an owner line counts only when it names a task of the epic
Given a stored red "python:test", the epic "demo" with the one task "task_01_fix", and five versions of its HLD: "Base gate owner: python:test -> task_01"; the same line with "task_09"; no owner line; "Base gate owner: python:test task_01"; and the first line inside a fenced code block
When "base-gate show --epic-dir demo" runs for each version
Then the first exits 0 and prints "BASE_GATE: RED python:test (owner task_01)"; the others exit 1 and print "python:test: owner task_09 is not a task of this epic", "python:test is red on the base and has no owner", "malformed line, expected 'Base gate owner: <provider>:<capability> -> task_NN': Base gate owner: python:test task_01" and "python:test is red on the base and has no owner"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_base_gate_integration.py::test_gpr_hp_01_the_base_is_tested_once_and_the_result_is_reused` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_base_gate_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase2b_cli_and_stage4.py tests/test_pcb_back_pressure_integration.py tests/test_slqr_quality_plan_resolver.py tests/test_task_contract_ergonomics_e2e.py tests/test_aeh_check_exposure_integration.py tests/test_polyglot_gate4.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_rotate_integration.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_ocl_addressed_table_and_close_epic_integration.py tests/test_vint_prove_reuse_and_faults_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/quality_check/resources/scripts/base_gate.py tests/gpr_support.py tests/test_gpr_base_gate_integration.py && ruff format --check skills/quality_check/resources/scripts/base_gate.py tests/gpr_support.py tests/test_gpr_base_gate_integration.py && mypy skills/quality_check/resources/scripts/base_gate.py tests/gpr_support.py tests/test_gpr_base_gate_integration.py --ignore-missing-imports --follow-imports=silent && python3 bin/d3nexus base-gate --help` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-01.xml tests/test_gpr_base_gate_integration.py` | exit 0; results build/test-results/gpr-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`base_gate.py`, constants)**: `SCHEMA_VERSION = 1`, `MAX_AGE_SEC = 7 * 24 * 3600`, `OUTPUT_LINES = 10`, `REGISTRY = ".agents/quality/check_quality.json"`, `RECEIPT = "build/quality/gate4_receipt.json"`, `HOST_CODES = frozenset({"host_busy", "host_low_swap_disk", "host_oom_guard_kill"})`. The file puts its own folder on `sys.path` and imports `verify_polyglot_registry as vpr`.
- **New contract (state)**: `@dataclass(frozen=True) class BaseState` with `status: str`, `red: tuple[str, ...] = ()`, `detail: str = ""`, `finished_at: float = 0.0`; `status` is `pass`, `red`, `unknown`, `not_evaluated` or `not_configured`. The property `known` is true for `pass` and `red`. `finished_at` is the time of a stored result, else `0.0`.
- **New contract (key and store)**:
  - `store_dir(root) -> Path | None`: the folder `base-gate` beside the folder that `vpr._load_capability_cache().cache_root(root)` returns, so `<git common dir>/d3nexus/base-gate`; `None` outside a git repository.
  - `code_key(root, ref) -> str`: `vpr.compute_code_tree_fingerprint(root, ref, extra_excluded=...)` with every path below `.devtool/` that `git ls-tree -r -z --name-only <ref> -- .devtool` prints. A failing `git ls-tree` raises `RuntimeError`.
  - The file `<code_key>.json` holds `schema`, `base_sha`, `kit_version`, `verdict` (`PASS` or `RED`), `red` (a list of `{"check": "<provider>:<capability>", "output": [<lines>]}`), `finished_at` (seconds) and `source` (`run` or `land`). It is written once, at the end, by `_write(path: Path, base_sha: str | None, payload: Mapping[str, Any]) -> None` with `vpr._atomic_write_json`; the function adds `schema`, `base_sha` and `kit_version`.
  - `_locked(path: Path, *, wait: bool) -> Iterator[bool]` is a context manager. It creates the folder, opens `<code_key>.lock` beside `<code_key>.json` and takes `fcntl.LOCK_EX`. When another process holds the lock, it yields `False` for `wait=False`; for `wait=True` it prints `base-gate: waiting for a run of the same code` to stderr, waits and yields `True`. The lock file stays in the folder.
  - `kit_version()` returns `vpr.read_kit_provenance()["version"]`.
- **New contract (`resolve_base(root, explicit) -> str`)**: `vpr._resolve_and_verify_base_ref` with the registry of the project; `RuntimeError` with its message when no base is found.
- **New contract (`read_state(root, base, *, now=None) -> BaseState`)**, in this order: no registry file gives `not_configured` with the detail `.agents/quality/check_quality.json not found`; no stored file gives `unknown` with `no stored result for this code`; a file that cannot be read, or that lacks a key, `unknown` with `the stored result is unreadable`; another schema or kit version, or a running kit whose version is `unknown`, `unknown` with `stored by kit <a>, the running kit is <b>`; an age below zero or above `MAX_AGE_SEC`, `unknown` with `the stored result is not from the last 7 days`; then `pass`, or `red` with the sorted names. A verdict that contradicts the `red` list is unreadable. The part that reads one file is `_read(path, now=None)`, so that `run_gate` can look again under the lock. No reader takes the lock.
- **New contract (`run_gate(root, base, *, force=False) -> BaseState`)**:
  1. Return the stored state when it is `not_configured`, when it is known and `force` is false, or when there is no store folder.
  2. Compute `code_key(root, base)` and the commit of `base` once, before anything runs, and take the lock of that key with `wait=True`. Everything below happens under the lock. Read the stored result again, and return it when it is known and `force` is false. A forced run that had to wait still runs the checks itself, so its result is the later one and replaces the other.
  3. When `code_key(root, "HEAD")` differs from that key, nothing runs: `nothing was run: HEAD holds code changes that <base> lacks`. When `vpr._check_clean_working_tree(root)` names files outside `.devtool/`, nothing runs: `nothing was run: uncommitted changes in <first five, joined with ", ">`.
  4. Start `verify_polyglot_registry.py <REGISTRY> --profile epic --base-ref <base> --execute --no-fail-fast --epic base-gate` in `root` with stdout captured and stderr passed through. Around it, keep the bytes of the receipt and write them back in a `finally` block; when there was no receipt, remove the one of the run. After the run, make both checks of step 3 again: when the checkout has changed, nothing is stored, and the reason is `not evaluated: after the run, <reason>`.
  5. Read the JSON on stdout. A blocker with a code of `HOST_CODES`, no provider result, or a status other than `PASS` without a red check gives `not evaluated: <message>`, and nothing is stored. Otherwise each check with the status `FAIL` or `BLOCKED`, and each blocker of a capability without a check, is one red entry with at most `OUTPUT_LINES` non-empty lines, taken from the end of its log file and cut to 300 characters each (`[SE-03]`).
  6. When nothing ran or nothing could be judged, a stored `pass` or `red` is returned with the reason as `detail`; else `not_evaluated` with the reason (`[SE-04]`). The stored file is not touched. Otherwise write the file with `source` `run` and return its state.
- **New contract (`store_from_receipt(root, base, receipt_path) -> str`)**: `no complete receipt` unless the receipt has `status` `PASS`, `profile` `epic` and `gate4_complete` true; `the receipt covers other code than <base>` when the keys of its `repository_sha` and of `base` differ. Then it takes the lock of the key with `wait=False`: `a run for the code of <base> is in progress` when it is held, and `a newer result is stored` when the stored result is known and its `finished_at` is later than the receipt's `timestamp`. Else it stores a `PASS` with `source` `land` and that `timestamp` as `finished_at`, and returns `stored`. A landing thus never waits for a run and never replaces a later result.
- **New contract (owners)**: `check_owners(hld_text, task_stems) -> (owners, problems)` reads the lines outside code fences that start with `Base gate owner:`, with or without a leading `- ` and with or without backticks around the two names. Problems: `malformed line, expected 'Base gate owner: <provider>:<capability> -> task_NN': <line>` and `<check>: owner <task_NN> is not a task of this epic`. `task_01` matches the stems `task_01` and `task_01_<name>`, and not `task_010`. `epic_texts(root, epic_dir) -> (hld_text, task_stems)` reads `<epic_dir>.md` or `<epic_dir>.en.md` and raises `RuntimeError` when there is none.
- **New contract (`judge(state, hld_text, task_stems) -> (line, problems)`)**: the line is `BASE_GATE: PASS`, `BASE_GATE: RED <names joined with ", ">` with ` (owner task_NN)` behind an owned name, `BASE_GATE: NOT_CONFIGURED (<detail>)` or `BASE_GATE: UNKNOWN (<detail>)`. The problems are those of `check_owners`, whatever the state is, and `<check> is red on the base and has no owner` for each red check without one.
- **New contract (command line)**: modes `run [--base REF] [--epic-dir NAME] [--force]`, `show [--base REF] [--epic-dir NAME]` and `store [--base REF] [--receipt PATH]`. Stdout holds the line of `judge` and one line per problem; `store` prints `base-gate: <result>`. A `detail` that the line does not contain goes to stderr as `warning: <detail>`. Exit `0` without a problem, `1` with one, `2` with `base-gate: <error>` on stderr after a `RuntimeError` or `OSError`. Without a registry every mode prints the `NOT_CONFIGURED` line and exits `0`.
- **Source (`bin/d3nexus:16`)**: one entry `"base-gate": "skills/quality_check/resources/scripts/base_gate.py",` after `"back-pressure"`.
- **New contract (`tests/gpr_support.py`, used by `task_03`, `task_05`, `task_06` and `task_08`)**: `BASE_GATE`, `VERIFY` and `INTEGRATE` (paths of the three scripts); `env(tmp_path, **overrides)`, the process environment without the ambient git variables, with the temporary home, a fixed git identity at `example.com`, `D3NEXUS_HOST_LOAD_MAX=0`, `D3NEXUS_HOST_MEMORY_GATE=0` and `D3NEXUS_HEAVY_QUALITY_SLOTS=0`; `run(tmp_path, cwd, script, *args, **overrides)`; `check(code)`, the command that runs a line of Python; `quality_files(checks, profiles=None)`, the files of a quality repository as `bdd_scenarios.md` defines it, with a passing check `architecture` in front, because the `epic` profile demands one; `stored(repo)`, the JSON files of the store; `put_state(repo, red=(), base="main")`, which writes a stored result for the code of `base` through `base_gate._write`; `start(tmp_path, cwd, script, *args)` and `until(condition, limit=60)`, a process with its pipes and a wait for a condition with a time limit; `waiting_check(tmp_path, red_from=None)`, the counter file, the flag file and a check that adds a line to the first, waits for the second and fails from its `red_from`-th run on; `epic_repo(tmp_path, checks=None, profiles=None)`, whose task files keep the status `todo`; `audited_epic(tmp_path, checks=None, *, done=True, evidence=True) -> FixtureEpic`, the audited epic of `bdd_scenarios.md`: `make_fixture_epic` of `tests/vint_support.py` with the files of a quality repository, the test file `tests/test_app_integration.py` for `DEMO-HP-01`, and one task `task_01_app` with the row `AUDIT_GREEN_ROW` of `tests/dtrp_support.py`; `epic_run(tmp_path, repo, profile="epic")`; `receipt(repo)`; `record_review(tmp_path, repo)`, which runs `_review` of `tests/test_g4t_pre_review_gate.py` and commits the record. It builds on `make_repo`, `commit`, `git` and `write_proof_receipt` of `tests/vint_support.py` and holds no test. It imports the other test modules inside the functions that need them.
- **New contract (busy host in `GPR-FR-01`)**: the case sets `D3NEXUS_HOST_LOAD_MAX=0.000001`, `D3NEXUS_HOST_LOAD_WAIT=0` and `D3NEXUS_LOCK_DIR` to a folder under `tmp_path`, and leaves `D3NEXUS_HEAVY_QUALITY_SLOTS` unset, because the load is only measured for a heavy check that needs a slot.
- **New contract (two processes in `GPR-ST-09`)**: the test starts the first run, waits until the counter file exists, starts the second run in the linked worktree and reads one line from its stderr, which must be the waiting line. Only then it creates the flag file. No step is a fixed sleep. Both processes are ended in a `finally` block.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_01_...`) and in its docstring (`[GPR-HP-01] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The first run executes the checks once, stores one file and prints `BASE_GATE: PASS`; the second executes none (V2) — V2 exit 0, 7 passed
- [x] An old, future, foreign or unreadable result is `UNKNOWN` with its reason and exit `0` (V2) — V2 exit 0, 7 passed
- [x] A red result lists every red check with at most ten lines each, survives a `.devtool/` commit, and is replaced by `--force` (V2) — V2 exit 0, 7 passed
- [x] The receipt and the working tree are unchanged after a run (V2) — V2 exit 0, 7 passed
- [x] A busy host, changed code, uncommitted code, a checkout that changes during the run or a missing registry stores nothing, and a forced run that cannot start keeps the stored file (V2) — V2 exit 0, 7 passed
- [x] Two runs of the same code in two worktrees execute the checks once, and a forced run after a running one executes them again and keeps the last word (V2) — V2 exit 0, 7 passed
- [x] A red check without an owner, a wrong line and an owner that is no task of the epic exit `1` with the exact text (V2) — V2 exit 0, 7 passed
- [x] `d3nexus base-gate` starts the script, and the suites of the command line pass (V3, V4, V5) — V3 exit 0, 92 passed; V4 exit 0, 111 passed; V5 exit 0
- [x] The static checks pass on the files of this task (V5) — V5 exit 0 (ruff check, ruff format --check, mypy, base-gate --help)
- [x] The seven assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-01.xml` (V6) — V6 exit 0, 7 passed, build/test-results/gpr-task-01.xml

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

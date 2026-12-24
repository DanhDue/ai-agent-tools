---
id: "task_06_review_records_section63_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-24T01:50:08Z"
completedAt: "2026-12-24T01:50:08Z"
labels: ["feature", "security", "architecture"]
order: "a06"
review_tier: "full"
---

# Task 06: Review Records Without Pool Profile Names, Section 63 and Acceptance

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Keep the names of pool profiles out of tracked review records and register the epic's suites (Unit 5 of the spec, observation `#2520`):

1. **`Skipped`**: the tracked record holds a summary. A skipped pool profile is counted under its reason; a provider that is not a pool profile keeps its text.
2. **`Profile`**: the tracked record holds `pool` for a named pool profile and `default` otherwise.
3. **The names stay available**: the profile that ran and the full list go to a git-ignored file under `build/reviews/`.
4. **Section `"63"`**: `scripts/verify.sh` runs the six suites of this epic, so the verify script, every gate and the release run the kit's own exposure scan.
5. **Release note**: `CHANGELOG.md` describes the epic under `## Unreleased`, with the steps a machine needs after the update.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/cross-model-review/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/dev-config/references/critic-settings.md`
- `skills/dev-implementation/references/critic-review.md`
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_rpe_review_exhaustion.py` (amend) — `L378`, `L380` and `L883` assert the name of a fixture profile in the record and in the header; the record now holds `pool`
- `tests/test_erif_runner_isolation_and_preflight_integration.py` (amend) — `L1244` asserts the entry of the pool profile `p1` in the `Skipped` line of a record; the line now holds the summary
- `tests/test_aeh_review_record_and_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/observation_log_tools.py`
- `tests/test_g4t_verify_flags.py`
- `tests/test_fam_runner_arbiter.py`
- `.gitignore`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- No parser reads a profile name from `Profile` or `Skipped` (Finding 1 of the HLD). The only code that read `Skipped` back is the ad-hoc path, which now takes the full list from a variable of the candidate walk.
- The three new functions are module-level and pure or write one file, so the suite tests them without a reviewer CLI.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `format_triage_header` (`L3547-L3580`, unchanged, prints the stored value), `_format_runtime_ledger_line` (`L5520-L5529`, unchanged, the form of a ledger entry), `_run_with_candidate_exhaustion` (`L5769`) with its locals `ledger` and `verdict_routing_meta` (`L5852-L5853`) and its nested functions `_finish_verdict` (`L5912-L5987`) and `_populate_verdict_meta` (`L5992-L6019`), `record_round` (`L9075-L9083`, unchanged).
  - `scripts/verify.sh`: the end of the suite list (`L900-L910`).
  - `skills/cross-model-review/SKILL.md` (`L68`), `skills/principal-review/SKILL.md` (`L67`), `skills/dev-config/references/critic-settings.md` (`L43`), `skills/dev-implementation/references/critic-review.md` (`L30`).
  - `tests/test_rpe_review_exhaustion.py` (`L376-L380`, `L882-L883`), `tests/test_erif_runner_isolation_and_preflight_integration.py` (`L1196-L1245`).
- **Downstream Callers**: `tests/test_rpe_review_exhaustion.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `tests/test_mrtr_cross_family_routing_integration.py` (its `Skipped` line holds `agy/default` only, which the summary keeps, so the file is run and not edited), `tests/test_fam_runner_arbiter.py`, `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_g4t_verify_flags.py` (compares the suite list with the test files on disk), `tests/test_fam_skill_contracts.py`, `tests/test_lte_skill_mass.py`, and the two `unittest` files `skills/dev-implementation/resources/scripts/test_run_external_review.py` and `skills/dev-implementation/resources/scripts/test_local_review.py`, which call `format_triage_header` and `record_round` and assert neither field.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-06, AEH-EC-06, AEH-ST-06, AEH-AR-06, AEH-FR-06

```gherkin
Scenario: [AEH-HP-06] [Tier C - Integration] the skipped pool profiles of a review are summarised as counts per reason
Given the ledger entries "claude/default: SKIPPED (quota 5H 3%)", "agy/prof_a: SKIPPED (disabled)", "agy/prof_b: SKIPPED (disabled)" and "agy/prof_c: SKIPPED (auth needed: token missing)"
When "run_external_review.summarise_skipped_ledger" runs on them
Then it returns "claude/default: SKIPPED (quota 5H 3%); 3 agy pool profiles (2 disabled, 1 auth needed)" and the result does not contain "prof_"

Scenario: [AEH-EC-06] [Tier C - Integration] the summary handles an empty ledger, a ledger without pool profiles, a single profile and a reason that starts with a digit
Given the four ledgers: empty; "codex/default: SKIPPED (binary not found on PATH)" alone; "agy/prof_a: SKIPPED (leased)" alone; and "agy/prof_a: SKIPPED (5H 3% below 15%)" with "agy/prof_b: SKIPPED (exhausted)"
When "run_external_review.summarise_skipped_ledger" runs on each
Then the results are the empty string, "codex/default: SKIPPED (binary not found on PATH)", "1 agy pool profile (1 leased)" and "2 agy pool profiles (1 exhausted, 1 other)"

Scenario: [AEH-ST-06] [Tier C - Integration] a recorded review round names the pool, and the profile name goes to the git-ignored log only
Given "run_external_review.record_profile_label" and "run_external_review.write_candidate_log" and a temporary repository root
When "record_profile_label" runs for ("agy", "prof_a"), ("agy", "default"), ("agy", None) and ("claude", "default"), and "write_candidate_log(<root>, 'principal', 'prof_a', ['agy/prof_b: SKIPPED (disabled)'])" runs
Then the four labels are "pool", "default", "default" and "default", exactly one file exists under "<root>/build/reviews/" whose name ends with ".candidates.log", and that file contains the lines "Profile: prof_a" and "agy/prof_b: SKIPPED (disabled)"

Scenario: [AEH-AR-06] [Tier C - Integration] section 63 of the verify script lists the six suites, the skills describe the two record fields, and the table of this epic parses
Given "scripts/verify.sh", "skills/cross-model-review/SKILL.md", "skills/principal-review/SKILL.md" and ".devtool/epic/account_exposure_hardening/account_exposure_hardening.md" of the repository
When the entries of section "63", the two skills and the section "Observations Addressed" of the HLD are read
Then section "63" lists exactly the six files "tests/test_aeh_*_integration.py" that exist on disk, each of the two skills contains "- **Profile**: default|pool" and does not contain "- **Profile**: <profile>", and "observation_log_tools.parse_observations_addressed" returns the resolved ids (2511, 2520) for the HLD

Scenario: [AEH-FR-06] [Tier C - Integration] a malformed pool entry is counted and its profile name is not written
Given the ledger entries "agy/prof_a SKIPPED" and "agy/prof_b: FAILED (timeout after 600s)" and "kiro/default: SKIPPED (credits 2.0 below 15.0)"
When "run_external_review.summarise_skipped_ledger" runs on them
Then it returns "kiro/default: SKIPPED (credits 2.0 below 15.0); 2 agy pool profiles (1 other, 1 timeout after)" and the result contains neither "prof_a" nor "prof_b"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_review_record_and_acceptance_integration.py::test_aeh_hp_06_skipped_pool_profiles_become_counts_per_reason` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_review_record_and_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpe_review_exhaustion.py tests/test_mrtr_cross_family_routing_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py tests/test_rpe_lifecycle_and_docs.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_skill_contracts.py tests/test_lte_skill_mass.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_secret_integration.py tests/test_aeh_keychain_rotate_integration.py tests/test_aeh_dashboard_state_integration.py tests/test_aeh_host_email_and_fixtures_integration.py tests/test_aeh_check_exposure_integration.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0 | — |
| V9 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_local_review.py` | exit 0 | — |
| V10 | TIER-B | `bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/cross-model-review/SKILL.md skills/principal-review/SKILL.md skills/dev-config/references/critic-settings.md skills/dev-implementation/references/critic-review.md CHANGELOG.md && ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/test_rpe_review_exhaustion.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_aeh_review_record_and_acceptance_integration.py && ruff format --check tests/test_rpe_review_exhaustion.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_aeh_review_record_and_acceptance_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/test_rpe_review_exhaustion.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_aeh_review_record_and_acceptance_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V11 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-06.xml tests/test_aeh_review_record_and_acceptance_integration.py` | exit 0; results build/test-results/aeh-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`summarise_skipped_ledger(entries: Sequence[str]) -> str`, `skills/dev-implementation/resources/scripts/run_external_review.py`)**: module-level.
  - An entry is a pool entry when it starts with `agy/` and the name that follows, up to the first `:` or white space, is not empty and not `default`.
  - The entries that are no pool entries keep their text and their order.
  - The reason of a pool entry is the text between its first `(` and its last `)`, cut at the first `:`, reduced to its leading words that hold no digit, stripped and lower-cased. It is `other` when the entry has no parentheses or nothing is left.
  - All pool entries become one item, placed after the other entries: `<n> agy pool profile` for `n == 1` and `<n> agy pool profiles` otherwise, followed by ` (` , the parts `<count> <reason>` joined with `, `, and `)`. The parts are sorted by descending count and then by reason (`[SE-06]`).
  - The items are joined with `; `. An empty input gives `""`.
- **New contract (`record_profile_label(provider: str, profile: str | None) -> str`)**: `pool` when `provider == "agy"` and `profile` is not empty and not `default`; `default` in every other case.
- **New contract (`write_candidate_log(root: Path, kind: str, profile: str | None, ledger: Sequence[str]) -> Path`)**: creates `root / "build" / "reviews"` when missing and writes `<kind>_<YYYYmmddTHHMMSSZ>_<pid>.candidates.log` there (UTC time, `os.getpid()`), holding the line `Profile: <profile or "default">` and then one line per ledger entry. It returns the path. The folder is git-ignored (`.gitignore` holds `build/`, and `_ensure_git_exclude` at `L4502` covers a consumer repository).
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py:5852-5853`)**: a third local, `skipped_full: list[str] = []`, is defined beside `ledger` and `verdict_routing_meta`.
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py:5992-6019`)**: `_populate_verdict_meta` stores the full list with `skipped_full[:] = skipped_items` and writes `verdict_routing_meta["Skipped"] = summarise_skipped_ledger(skipped_items)` when the list is not empty. The value of `Family` is unchanged.
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py:5950-5955`)**: the ad-hoc path of `_finish_verdict` no longer splits the stored text; `skipped_items` is `list(skipped_full)` when that list is not empty, else `list(ledger)`. Its output goes to the terminal and to git-ignored files, so it keeps the names.
- **Source (`skills/dev-implementation/resources/scripts/run_external_review.py:5975-5987`)**: on the record path, `merged_extra["Profile"]` is `record_profile_label(provider, profile)`, and `write_candidate_log(root, kind, profile, skipped_full or ledger)` runs before `record_round`. An `OSError` of the log write is ignored; the round is still recorded.
- **Source (`skills/cross-model-review/SKILL.md:68`, `skills/principal-review/SKILL.md:67`)**: the text `` `- **Profile**: <profile>` `` becomes `` `- **Profile**: default|pool` ``. No other text of the two files changes.
- **Source (`skills/dev-config/references/critic-settings.md:43`, `skills/dev-implementation/references/critic-review.md:30`)**: the text `` `- **Skipped**: <ledger>` `` becomes `` `- **Skipped**: <summary>` `` followed by the clause that pool profiles are written as counts per reason and that the list per candidate is in `build/reviews/`.
- **Source (`scripts/verify.sh:908-910`)**: directly after the Section `"62"` entry, add the comment `# 63. Account Exposure Hardening suites` and six entries of the form `("63", "pytest", "<path>", 20, <flag>),` for `tests/test_aeh_keychain_secret_integration.py`, `tests/test_aeh_keychain_rotate_integration.py`, `tests/test_aeh_dashboard_state_integration.py`, `tests/test_aeh_host_email_and_fixtures_integration.py`, `tests/test_aeh_check_exposure_integration.py` and `tests/test_aeh_review_record_and_acceptance_integration.py`, in this order. The fifth element is `True` for `tests/test_aeh_host_email_and_fixtures_integration.py`, `tests/test_aeh_check_exposure_integration.py` and `tests/test_aeh_review_record_and_acceptance_integration.py` (suites that a documentation-only change affects) and `False` for the other three.
- **Source (`tests/test_rpe_review_exhaustion.py:378`, `:380`, `:883`)**: the three assertions expect `- **Profile**: pool` and `• Profile: pool`. Where the test can reach the repository root of its fixture, it also asserts that a file `*.candidates.log` under `build/reviews/` holds the line `Profile: ` followed by the fixture name.
- **Source (`tests/test_erif_runner_isolation_and_preflight_integration.py:1244`)**: the record of that test holds one pool entry, `agy/p1: FAILED at runtime (quota: …)`. The assertion expects the text `1 agy pool profile (1 quota)` in the record and that the record does not hold `agy/p1`; the test also asserts that one file `*.candidates.log` under `build/reviews/` of its fixture repository holds a line that starts with `agy/p1: FAILED at runtime (quota:`. The assertion on `claude/default` at `L1243` stays.
- **Source (`tests/test_mrtr_cross_family_routing_integration.py:527-533`)**: not edited. `test_mrtr_ec_02` runs without a pool, so its `Skipped` line holds `agy/default: FAILED at runtime (…)`, which is no pool entry and keeps its text.
- **Source (`CHANGELOG.md`, `## Unreleased`)**: entries in the form of the section. Changed: the keychain password is read from `AGY_KEYCHAIN_PASS` or `~/.d3nexus/keychain_pass`, and a profile whose keychain stays locked shows `AUTH NEEDED` with the reason; the quota dashboard keeps its state in `~/.d3nexus/quota_dashboard/`; the audit reads the host address from `AGY_HOST_EMAIL` or `~/.d3nexus/host_email`; review records hold `pool` and counts per reason. Added: `d3nexus keychain-rotate`, `d3nexus check-exposure`, `check-quota --render-dashboard`, `D3NEXUS_QUOTA_STATE_DIR`. A paragraph "After updating" gives the steps for a machine: create `~/.d3nexus/keychain_pass` (mode `600`), run `d3nexus keychain-rotate --apply` because the old password is in the public history, create `~/.d3nexus/host_email`, and run `git restore -- skills/check-quota/resources/dashboard/quota_dashboard.html` in a plugin clone whose page was modified by the old dashboard.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). The suite loads `run_external_review` from its path and calls the three functions directly. `AEH-AR-06` reads `scripts/verify.sh` as text, takes the paths of the suite entries whose first element is `"63"` and compares them with `sorted(glob("tests/test_aeh_*_integration.py"))` as sets; it loads `scripts/observation_log_tools.py` from its path and calls `parse_observations_addressed` on the text of this epic's HLD, where the expected resolved ids are `(2511, 2520)`.
- **New contract (`(Gate 5)` items)**: the `(Gate 5)` items below are done after Role 1.0 signs Gate 5: the first by Role 2.2 in the main checkout before the land, the next three by Role 2.1 after it. No worker creates a file under `~/.d3nexus/`, writes a card into `.devtool/features/`, or runs `d3nexus obs-close-epic`.

## Definition of Done

- [x] `Skipped` holds counts per reason for pool profiles and the text of every other entry; no profile name of a pool entry reaches the tracked record (V2) — V2 exit 0, 5 passed; AEH-HP-06/EC-06/FR-06 assert no pool name in the summary
- [x] `Profile` holds `pool` or `default`, and the name of the profile that ran is in a `*.candidates.log` under `build/reviews/` (V2, V3) — V2 exit 0, 5 passed; V3 exit 0; candidates.log asserted in the rpe and erif suites
- [x] The four documents describe the two fields as the code writes them (V2, V6) — V2 exit 0 (AEH-AR-06); V6 exit 0
- [x] Section `"63"` of `scripts/verify.sh` lists exactly the six `tests/test_aeh_*_integration.py` files, and the suite audit passes (V2, V5) — V2 exit 0 (AEH-AR-06 compares six entries with disk); V5 exit 0
- [x] The review suites pass with the changed assertions, and the five suites of Tasks 01 to 05 pass together with this task's changes (V3, V4, V7, V8, V9) — V3, V4, V7, V8, V9 exit 0 on rerun at 886fbc58; `check_exposure.py` self-scan clean
- [x] `CHANGELOG.md` holds the entries and the "After updating" steps under `## Unreleased` (V10) — V10 exit 0
- [x] `bash -n` and the document check pass; `ruff check` and `mypy` pass on every Allowed Python file, and `ruff format --check` on the files that passed it before this task (V10) — V10 exit 0; ruff format --check clean on the three test files, run_external_review.py was not format-clean before this task
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-06.xml` (V11) — V11 exit 0, 5 passed, 0 failures, build/test-results/aeh-task-06.xml written
- [ ] The modified dashboard page of the main checkout is restored with `git restore -- skills/check-quota/resources/dashboard/quota_dashboard.html` before the epic lands (Gate 5)
- [ ] Role 1.0 confirms the outcomes of this epic's table (`2511`, `2520` resolved); after landing, `d3nexus obs-close-epic account_exposure_hardening --base main` closes them (Gate 5)
- [ ] `~/.d3nexus/host_email` is created with mode `600` by a script that prints nothing (Gate 5)
- [ ] The backlog card `.devtool/features/task_01_replace_host_profile_names_in_tracked_files.md` (epic `account_exposure_hardening_followups`, status `backlog`) is written with the count that `d3nexus check-exposure` prints for rule E3 (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 03](../../epic/account_exposure_hardening/task_03_dashboard_state_outside_the_repository.md), [Task 05](../../epic/account_exposure_hardening/task_05_exposure_check_and_allowlist.md)

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

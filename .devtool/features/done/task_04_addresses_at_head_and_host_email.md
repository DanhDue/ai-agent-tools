---
id: "task_04_addresses_at_head_and_host_email"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-24T01:08:02Z"
completedAt: "2026-12-24T01:08:02Z"
labels: ["feature", "security"]
order: "a04"
review_tier: "full"
---

# Task 04: Addresses at HEAD and the Host Address

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Leave no account address in a tracked file and take the host owner's address from the host (Unit 3 of the spec):

1. **`host_email()`**: `skills/audit-account-block/resources/scripts/audit_account_block.py` reads the host owner's address from `AGY_HOST_EMAIL`, then from `<real home>/.d3nexus/host_email`. The seven places that compare against a literal use it.
2. **Not configured**: with no address the bleed check is off, the report says so once, and the remediation that rewrites a login name is skipped.
3. **Addresses replaced by value**: every address on an account or vendor domain in the 22 files below, and in the documents in Vietnamese, becomes a fixture on a reserved domain. One map keeps the replacement consistent across files, lives outside the repository and is deleted after the run.

## Files

Allowed files:
- `skills/audit-account-block/resources/scripts/audit_account_block.py`
- `skills/audit-account-block/references/profile-isolation-and-remediation.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_01_account_block_safety_and_visual_companion.md`
- `.devtool/epic/autonomous_lifecycle_runner/principal_review.md`
- `.devtool/epic/review_triage_standardization/review_results.md`
- `.devtool/epic/setup_shared_contracts/review_results.md`
- `.devtool/epic/web_quality_check_and_integration_gate/review_results.md`
- `docs/superpowers/plans/2026-11-18-check-quota-dynamic-provider-account-tiers.md`
- `docs/superpowers/plans/2026-11-24-dynamic-google-profile-data.md`
- `docs/superpowers/specs/2026-11-08-kiro-quota-provider-design.en.md`
- `**/*.vi.md` — changed by the replacement script only, by value; the worker does not open, list or name these files, and the script prints one count for them
- `tests/conftest.py` (amend) — the autouse fixture of Task 01 also sets `AGY_HOST_EMAIL` to `owner@example.com`, so that no suite reads the private file of the host
- `skills/audit-account-block/resources/scripts/test_audit_account_block.py` (amend) — one address becomes a fixture; the module sets `AGY_HOST_EMAIL` for its tests, as it does for the password
- `scripts/test_resume_context.py` (amend) — one address becomes a fixture
- `tests/test_agy_quota.py` (amend) — addresses become fixtures; no assertion logic changes
- `tests/test_asdl_account_block_and_companion_integration.py` (amend) — addresses become fixtures; the host owner's address becomes `owner@example.com`, which the fixture configures
- `tests/test_check_quota_dynamic_provider_tiers.py` (amend) — addresses become fixtures; no assertion logic changes
- `tests/test_claude_quota.py` (amend) — same reason
- `tests/test_cqra_quota_discovery.py` (amend) — same reason
- `tests/test_cqra_quota_ui.py` (amend) — same reason
- `tests/test_kiro_quota.py` (amend) — same reason
- `tests/test_phase2a_validator_parity.py` (amend) — same reason
- `tests/test_aeh_host_email_and_fixtures_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/keychain_secret.py`
- `scripts/remediate_profiles.py`
- `skills/check-quota/resources/dashboard/quota_dashboard.html`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The replacement is one script that reads `git ls-files -z`, builds the map and rewrites the files. It prints the number of files and tokens it changed and nothing else. The script and the map live in a folder made with `mktemp -d` outside the repository and are deleted when the task's checks pass.
- No product code derives a behaviour from the domain of an address; the only composed address is the fallback `<name>@` plus a mail domain, which stays composed in the code.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/audit-account-block/resources/scripts/audit_account_block.py`: `_classify_oauth_token_row` (`L513-L545`), `_evaluate_identity_state` (`L548-L581`), the login-name block of `remediate_single_profile` (`L1222-L1242`), `print_audit_report` (`L1394-L1400`).
  - `.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md`: 7 address tokens (`L32-L172`).
  - `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`: 6 address tokens (`L44-L46`).
  - `.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_01_account_block_safety_and_visual_companion.md`: 6 address tokens (`L73-L75`).
  - `.devtool/epic/autonomous_lifecycle_runner/principal_review.md`: 3 address tokens (`L6550-L14806`).
  - `.devtool/epic/review_triage_standardization/review_results.md`: 2 address tokens (`L6076-L6078`).
  - `.devtool/epic/setup_shared_contracts/review_results.md`: 7 address tokens (`L5840-L19412`).
  - `.devtool/epic/web_quality_check_and_integration_gate/review_results.md`: 4 address tokens (`L64544-L132394`).
  - `docs/superpowers/plans/2026-11-18-check-quota-dynamic-provider-account-tiers.md`: 1 address token (`L94-L95`).
  - `docs/superpowers/plans/2026-11-24-dynamic-google-profile-data.md`: 4 address tokens (`L73-L199`).
  - `docs/superpowers/specs/2026-11-08-kiro-quota-provider-design.en.md`: 2 address tokens (`L103-L142`).
  - `scripts/test_resume_context.py`: 1 address token (`L820-L821`).
  - `skills/audit-account-block/references/profile-isolation-and-remediation.md`: 5 address tokens (`L11-L164`).
  - `skills/audit-account-block/resources/scripts/test_audit_account_block.py`: 1 address token (`L123-L124`).
  - `tests/test_agy_quota.py`: 2 address tokens (`L323-L1056`).
  - `tests/test_asdl_account_block_and_companion_integration.py`: 18 address tokens (`L350-L1058`).
  - `tests/test_check_quota_dynamic_provider_tiers.py`: 29 address tokens (`L437-L1895`).
  - `tests/test_claude_quota.py`: 8 address tokens (`L328-L1064`).
  - `tests/test_cqra_quota_discovery.py`: 4 address tokens (`L381-L959`).
  - `tests/test_cqra_quota_ui.py`: 8 address tokens (`L304-L1266`).
  - `tests/test_kiro_quota.py`: 4 address tokens (`L27-L60`).
  - `tests/test_phase2a_validator_parity.py`: 4 address tokens (`L240-L796`).
- **Downstream Callers**: `scripts/remediate_profiles.py` and `scripts/dev_config.py` import or run the audit script; the eight suites and the two `unittest` files in Allowed files.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-04, AEH-EC-04, AEH-ST-04, AEH-AR-04, AEH-FR-04

```gherkin
Scenario: [AEH-HP-04] [Tier C - Integration] the host owner's address comes from the variable or from the private file
Given "AGY_HOST_EMAIL" is set to "Owner@Example.com" in a first step, and in a second step it is unset while the temporary home holds ".d3nexus/host_email" with the line "owner@example.com"
When "audit_account_block.host_email()" runs in each step, and "audit_account_block._classify_oauth_token_row" runs for the profile "prof_a" with a token row whose decoded text contains "owner@example.com"
Then "host_email()" returns "owner@example.com" in both steps and the classification holds "host_email_bleed" equal to True

Scenario: [AEH-EC-04] [Tier C - Integration] every address in a tracked file is on a reserved domain and the synthetic fallback is composed, not written out
Given the tracked files of the repository whose names do not end with ".vi.md"
When each is searched for a token of the form local part, "@", domain
Then every token is on the domain "example.com", "example.net" or "example.org", or on a domain that ends with ".example", ".internal", ".invalid", ".local", ".localhost" or ".test", or is one of the three tokens "abc123@o1.ingest.sentry.io", "n@pytest.mark.skip" and "n@router.post", and "scripts/agy_quota.py" still contains the text that begins with a closing brace and continues "@gmail.com" exactly twice

Scenario: [AEH-ST-04] [Tier C - Integration] without a configured host address the bleed check is off, says so once, and nothing is compared against an empty address
Given "AGY_HOST_EMAIL" is unset and the temporary home holds no ".d3nexus/host_email"
When "audit_account_block.host_email()", "audit_account_block._classify_oauth_token_row" for the profile "prof_a" with a token row whose decoded text contains "owner@example.com", "audit_account_block._evaluate_identity_state('user@example.com', 'user@example.com', False, <that classification>)" and "audit_account_block.host_email_notice()" run, the last one twice
Then "host_email()" returns the empty string, the classification holds "host_email_bleed" equal to False, the identity state is the pair (True, False), and "host_email_notice()" returns a line that starts with "host_email_bleed: not configured" the first time and the empty string the second time

Scenario: [AEH-AR-04] [Tier C - Integration] the documents in Vietnamese hold no address on an account domain, counted without naming them
Given the tracked files of the repository whose names end with ".vi.md"
When each is searched for a token of the form local part, "@", domain
Then the count of tokens whose domain is not "example.com", "example.net" or "example.org" and does not end with ".example", ".internal", ".invalid", ".local", ".localhost" or ".test" is 0, and the assertion message of the test holds that count only

Scenario: [AEH-FR-04] [Tier C - Integration] a host address without an at sign is ignored with one warning
Given two cases: "AGY_HOST_EMAIL" is set to "owner-at-example"; "AGY_HOST_EMAIL" is unset and the temporary home holds ".d3nexus/host_email" with the line "not an address"
When "audit_account_block.host_email()" runs twice in each case
Then every call returns the empty string and stderr holds exactly one line for each case that starts with "warning: ignoring host address" and ends with "not an address"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_host_email_and_fixtures_integration.py::test_aeh_ec_04_no_account_domain_in_tracked_files` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_host_email_and_fixtures_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_quota.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_kiro_quota.py tests/test_phase2a_validator_parity.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_account_block_and_companion_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_check_quota_dynamic_provider_tiers.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cqra_quota_ui.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m unittest skills/audit-account-block/resources/scripts/test_audit_account_block.py` | exit 0 | — |
| V8 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py` | exit 0 | — |
| V9 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/audit-account-block/references/profile-isolation-and-remediation.md && ruff check skills/audit-account-block/resources/scripts/audit_account_block.py skills/audit-account-block/resources/scripts/test_audit_account_block.py tests/conftest.py scripts/test_resume_context.py tests/test_agy_quota.py tests/test_asdl_account_block_and_companion_integration.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_cqra_quota_ui.py tests/test_kiro_quota.py tests/test_phase2a_validator_parity.py tests/test_aeh_host_email_and_fixtures_integration.py && ruff format --check tests/conftest.py tests/test_agy_quota.py tests/test_asdl_account_block_and_companion_integration.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_cqra_quota_ui.py tests/test_kiro_quota.py tests/test_phase2a_validator_parity.py tests/test_aeh_host_email_and_fixtures_integration.py && mypy skills/audit-account-block/resources/scripts/audit_account_block.py skills/audit-account-block/resources/scripts/test_audit_account_block.py tests/conftest.py scripts/test_resume_context.py tests/test_agy_quota.py tests/test_asdl_account_block_and_companion_integration.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_cqra_quota_ui.py tests/test_kiro_quota.py tests/test_phase2a_validator_parity.py tests/test_aeh_host_email_and_fixtures_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V10 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-04.xml tests/test_aeh_host_email_and_fixtures_integration.py` | exit 0; results build/test-results/aeh-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`host_email() -> str`, `skills/audit-account-block/resources/scripts/audit_account_block.py`)**: a non-empty `AGY_HOST_EMAIL` is taken first, then the first line of `Path(keychain_secret.real_home()) / ".d3nexus" / "host_email"` when that file can be read. A value is stripped and lower-cased. A value without `@` is ignored with the line `warning: ignoring host address from <source>: not an address` on stderr, where `<source>` is `AGY_HOST_EMAIL` or the path of the file, and the next source is tried. With no value the result is `""`. Each warning line is written once per process; the lines already written are kept in the module set `_HOST_EMAIL_MESSAGES`. `_reset_host_email_notice() -> None` clears the set; it exists for tests, so that a test that asserts on a warning or on the notice does not depend on the tests that ran before it.
- **New contract (`host_email_notice() -> str`)**: returns `""` when `host_email()` is not empty. Otherwise it returns `host_email_bleed: not configured (set AGY_HOST_EMAIL or create <path>)` the first time in a process and `""` afterwards, using the same set.
- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py:538-540`)**: `host_email_bleed` is `True` only when the profile is not the owner profile (the comparison of `L539` is unchanged), `host_email()` is not empty and the address occurs in one of the views.
- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py:558-580`)**: with `host = host_email()`, the term of `L560` becomes `(not host or last_norm != host)`, and the two terms of `L571-L572` become `(bool(host) and (last_norm == host or primary_norm == host))`. The other terms are unchanged.
- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py:1222-1238`)**: with no host address the block that sets `target_email` is skipped as a whole, because its second branch cannot rule out that `primary_email` is the host address. With an address, the three comparisons against the literal compare against `host_email()`. The composed fallback of `L1231` is unchanged.
- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py:1394-1400`)**: `print_audit_report` prints the result of `host_email_notice()` as one line after the totals line when it is not empty.
- **New contract (replacement map)**: applied to every tracked file; the files of Allowed files are the ones that change.
  - A token is found with the pattern `[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})`. A token whose domain is `example.com`, `example.net` or `example.org`, or ends with `.example`, `.internal`, `.invalid`, `.local`, `.localhost` or `.test`, and the three tokens `abc123@o1.ingest.sentry.io`, `n@pytest.mark.skip` and `n@router.post` are left alone.
  - The literal that `skills/audit-account-block/resources/scripts/audit_account_block.py:560` compares against becomes `owner@example.com` wherever it occurs.
  - A token on a vendor domain (`anthropic.com`, `openai.com`, `e.com`, or a domain that ends with `.dev`) keeps its local part, and its domain becomes the first label followed by `.example`, for example `kiro.example`.
  - Every other token becomes `user01@example.com`, `user02@example.com` and so on. The number is given in the order in which a distinct lower-cased token first appears when the tracked files are read in sorted path order, so one address has one fixture in every file.
  - A test that asserts the composed fallback of a profile name writes the expected value as a composition (the name, `"@"` and the domain as separate strings), so that the file holds no token.
- **Source (`tests/conftest.py`)**: the fixture `_aeh_host_state_isolation` also runs `monkeypatch.setenv("AGY_HOST_EMAIL", "owner@example.com")`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). A fixture of `tests/test_aeh_host_email_and_fixtures_integration.py` calls `audit_account_block._reset_host_email_notice()` and `keychain_secret._reset_warnings()` before each test and removes `AGY_HOST_EMAIL` where the scenario says it is unset. `AEH-EC-04` and `AEH-AR-04` read `git ls-files -z` of the repository; `AEH-AR-04` puts only the count into its assertion message and never a path or a token; `AEH-EC-04` reports `path:line` of a failing token and never its text. Both hold their own copy of the reserved domains, because the allowlist file is created by Task 05.

## Definition of Done

- [x] `host_email()` returns the lower-cased address of the variable or of the private file, and ignores a value without `@` with one warning (V2) — exit 0, 5 passed (HP-04, FR-04)
- [x] With no address the bleed check is off, the notice is given once, and the login-name block of the remediation is skipped (V2) — exit 0, 5 passed (ST-04); block guarded by `if row and host`
- [x] Every address in a tracked file is on a reserved domain or is one of the three public tokens, and the composed fallback stays composed in the code (V2) — exit 0, 5 passed (EC-04), 22 files rewritten, 0 foreign tokens left
- [x] The documents in Vietnamese hold no such address, checked by count (V2) — exit 0, 5 passed (AR-04), count 0
- [x] The suites whose fixtures changed pass without a change to their assertion logic (V3, V4, V5, V6, V7, V8) — V3-V8 exit 0; one expected literal in scripts/test_resume_context.py:828 follows its fixture
- [x] The replacement script and its map are deleted, and `git status --porcelain` lists no file of theirs (V2) — temp folder removed, porcelain lists only Allowed files and the evidence file
- [x] The document check passes; `ruff check` and `mypy` pass on every Allowed Python file, and `ruff format --check` on the files that passed it before this task (V9) — exit 0, 0 findings, mypy 13 files clean
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-04.xml` (V10) — exit 0, 5 passed

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/account_exposure_hardening/task_01_keychain_secret_and_unlock_call_sites.md), [Task 03](../../epic/account_exposure_hardening/task_03_dashboard_state_outside_the_repository.md)

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch. The revert brings the addresses back into the tree, so Task 05 must be reverted with it.

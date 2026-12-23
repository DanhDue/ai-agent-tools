# Account Exposure Hardening Design

- **Date**: 2026-12-24
- **PIC**: danhdue
- **Epic name**: `account_exposure_hardening`
- **Scope**: Take the keychain password, the live quota snapshot and the real account addresses out of the tracked files of this public repository, and add a check that keeps them out.
- **Source**: Section 2 of [the kit open-work checklist](../../../docs/reports/2026-12-23-kit-open-work-checklist.md); observations 2511 and 2520.
- **Status**: Approved (Gate 1, 2026-12-24)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem](#problem)
- [Decisions for Role 1.0 at Gate 1](#decisions-for-role-10-at-gate-1)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Observations Addressed](#observations-addressed)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

Each claim was checked against `main` at `bd27f195` on 2026-12-24. Counts were taken by scripts that print file names and numbers only; no password, address or profile name is quoted in this document.

| Claim | Result | Evidence |
| :--- | :--- | :--- |
| The keychain password is a literal in four scripts and one reference document. | Confirmed, and in no other tracked file. | Constant `KC_PASS`: `scripts/agy_quota.py:775`, `skills/refresh-session/resources/scripts/refresh_session.py:36`, `skills/audit-account-block/resources/scripts/audit_account_block.py:100`. Inline: `scripts/remediate_profiles.py:229`. Quoted: `skills/audit-account-block/references/profile-isolation-and-remediation.md:181`. |
| Only the audit script accepts an override. | Confirmed. | `audit_account_block.py:445` reads `AGY_KEYCHAIN_PASS` with the constant as default and returns without an unlock when the value is empty (`:446-447`). The other unlock calls pass the constant: `agy_quota.py:904`, `:1551`, `:1724`, `:1846`, `:5412`; `refresh_session.py:1303`, `:1695`. |
| A scheduled refresh job does not see the shell environment. | Confirmed. | The launchd property list that `refresh_session.py` writes sets `HOME`, `REAL_HOME` and `PATH` only (`:745-753`). |
| The tracked dashboard page is also the quota cache. | Confirmed. | `load_cached_profiles()` parses the block after `const PROFILES_DATA =` out of the page (`agy_quota.py:4484-4496`); two code paths write the block back into the page (`:4504-4507`, `:4626-4628`) and then into copies under plugin install paths and one hard-coded profile home (`:4508-4520`, `:4630-4641`). The committed page holds 30 profile entries, each with an address. |
| The page changes on every refresh and is exempted from clean-tree checks. | Confirmed. | `scripts/_bookkeeping_paths.py:19` lists it under `ALWAYS_EXEMPT`. |
| The quota skill embeds the page from the skill directory. | Confirmed. | `skills/check-quota/SKILL.md:24` (`file://<skill_dir>/resources/dashboard/quota_dashboard.html`). The web mode serves the same file (`agy_quota.py:5933-5941`). |
| Tracked files hold 42 distinct Gmail addresses. | Confirmed. | 17 have a local part equal to a profile directory on this host. They are in the dashboard page, six test files under `tests/`, three files of the `audit-account-block` skill, the records of four epics under `.devtool/epic/`, plans under `docs/superpowers/`, and one unit test under `scripts/`. |
| The audit script compares against one real address. | Confirmed. | `audit_account_block.py:540`, `:560`, `:571-572`, `:1224`, `:1229`, `:1235`. |
| A review record names the pool profiles it skipped. | Confirmed. | `run_external_review.py:6019` joins the per-candidate ledger into the `Skipped` field of the tracked record. The `Profile` field is written at `:5976` and read back at `:9075-9083` and `:10176`. What the last reader does with the name is `[unverified]`; the HLD checks it. |
| The release has no exposure check. | Confirmed. | `scripts/release.sh:183` runs the verify step, then tags and pushes (`:226-233`). `scripts/verify.sh` has no section that scans for addresses or the password. |
| No test names the constant `KC_PASS`. | Confirmed. | No match in `tests/`, `scripts/test_*.py` or the test files under `skills/`. One suite sets `AGY_KEYCHAIN_PASS`: `tests/test_asdl_account_block_and_companion_integration.py`. |

One change outside the repository is already made, at the request of Role 1.0 on 2026-12-24: the function `ag_run` in the host `~/.zshrc` no longer holds the password. It reads `AGY_KEYCHAIN_PASS`, then the file `~/.d3nexus/keychain_pass` (mode `600`), and returns `1` with a message when neither gives a value. The file was created with the current password. A backup of the previous `~/.zshrc` exists with mode `600`.

## Problem

1. **A credential is public.** The password that unlocks every profile keychain is in five tracked files of a public repository and in its history.
2. **A cache of live account data is a tracked file.** Every quota refresh rewrites the dashboard page with the status and address of each account. The committed copy published 30 of them, and the file is permanently modified in every checkout that runs the dashboard.
3. **Real addresses are fixtures.** Tests, skill documents and epic records use real account addresses where an invented one would do, and one script holds an address in its logic.
4. **Nothing stops the next one.** The release of `1.47.0` pushed six new addresses after a manual scan that judged them by their spelling (observation 2511).
5. **Review records publish host inventory.** Each record that skipped pool profiles lists them by name (observation 2520).

## Decisions for Role 1.0 at Gate 1

Role 1.0 chose the recommended answer of all six decisions on 2026-12-24 and approved Gate 1 the same day, with hardening notes that the design below includes: how the password file is opened and checked, the modes of the state folder and its files, a literal replacement of the data block, an absolute path in the skill, a replacement map that never enters the repository, and a wider name match in rule E2. The alternatives are kept as a record of what was not chosen.

| # | Decision | Recommended | Alternative | Section affected |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Where does a script get the keychain password? | The environment variable `AGY_KEYCHAIN_PASS`, then the untracked file `~/.d3nexus/keychain_pass` with mode `600`. | The environment variable only. | [Unit 1](#unit-1-the-keychain-password-leaves-the-repository) |
| D2 | How is the password changed on a machine? | A command, `d3nexus keychain-rotate`, changes it on every profile keychain and prints counts. | Role 1.0 changes each keychain by hand. | [Unit 1](#unit-1-the-keychain-password-leaves-the-repository) |
| D3 | Where does the dashboard data live? | Outside the repository. The tracked page is a template with an empty data block. | The page is still rewritten, in a git-ignored copy. | [Unit 2](#unit-2-the-dashboard-data-leaves-the-tracked-page) |
| D4 | What happens to the addresses at `HEAD`? | They are replaced by invented addresses in code, tests, documents and epic records. The host owner's address moves to untracked configuration. History is not rewritten. | Code and tests only; epic records stay. | [Unit 3](#unit-3-addresses-at-head) |
| D5 | Are profile directory names treated like addresses? | Not in this epic. New records stop naming them and the check counts them as a warning; replacing the existing ones is a backlog card. | Replace every name now, in about 170 files. | [Unit 4](#unit-4-a-check-that-keeps-them-out), [Unit 5](#unit-5-review-records-name-no-pool-profile) |
| D6 | Where does the check run? | In `scripts/verify.sh`, which every gate and the release run. | In `scripts/release.sh` only, before the push. | [Unit 4](#unit-4-a-check-that-keeps-them-out) |

## Evaluated Approaches

The approaches are compared on one case: a scheduled quota refresh runs at night, under launchd, after a reboot, with every profile keychain locked.

| Approach | What happens in that case | Cost |
| :--- | :--- | :--- |
| **A. Environment variable only** | The job has no variable, because launchd does not read the shell profile. The unlock is skipped and every profile reports that the password is not configured, until the variable is also written into the job's property list. | The password is exported to every process a shell starts, and copied into a second file per scheduled job. |
| **B. Variable, then one untracked file (chosen)** | The job reads the file and unlocks as it does today. | One file with mode `600` under `~/.d3nexus/`, which already holds the profile pool and persona configuration. |
| **C. Store the password in the login keychain** | The job reads it with `security find-generic-password`. After a reboot the login keychain is unlocked by the user's login, so this works; from a profile home the default keychain is the profile's own and the item is not found. | A second lookup path that depends on which home the caller runs in, the cause of the dialogs fixed in `e19dbde9`. |

Approach B is chosen. The variable stays first so that a test or a one-off command can override the file.

## Design

### Structural Inventory

- **New module**: `scripts/keychain_secret.py`, the only place that knows where the password comes from.
- **New commands**: `d3nexus keychain-rotate` (`scripts/keychain_rotate.py`) and `d3nexus check-exposure` (`scripts/check_exposure.py`).
- **New tracked file**: `scripts/exposure_allowlist.json`.
- **New untracked files on a host**: `~/.d3nexus/keychain_pass`, `~/.d3nexus/host_email`, and the folder `~/.d3nexus/quota_dashboard/` with the cache and the rendered page.
- **New section** in `scripts/verify.sh` that runs the exposure check.
- No new service, queue or background job.

### Unit 1: The Keychain Password Leaves the Repository

- **One reader.** `read_keychain_pass()` returns the value of `AGY_KEYCHAIN_PASS` when it is non-empty. Otherwise it reads the first line of `$REAL_HOME/.d3nexus/keychain_pass`, without the trailing newline; when `REAL_HOME` is unset the user's home folder is used. The file is opened without following a symbolic link. A file that is not a regular file, that the current user does not own, or that group or others can access, is ignored with one warning on stderr. With no value the function returns an empty string.
- **One unlock helper.** `unlock_profile_keychain(path)` returns `False` without calling `security` when there is no password, and otherwise the result of `security unlock-keychain`.
- **Call sites.** The three constants and the inline literal are removed. Each of the nine unlock calls goes through the helper. A secret read of a profile keychain (`find-generic-password` with `-w` or `-g`) runs only after the helper returned `True`; the audit script already works this way. A script under `skills/` adds the kit's `scripts/` folder to `sys.path`, as `scripts/remediate_profiles.py:24` does for the audit script folder.
- **No password configured.** The profile is reported with the reason `keychain password not configured`. No dialog can appear, because no secret read is attempted on a keychain that was not unlocked.
- **The reference document** shows the variable and the file path in its two command examples and no value.
- **Rotation.** `d3nexus keychain-rotate` reads the current password with `read_keychain_pass()` and asks for the new one twice on the terminal. Without `--apply` it prints how many profile keychains it would change and stops. With `--apply` it runs `security set-keychain-password` on each `antigravity_homes/<profile>/Library/Keychains/<profile>.keychain-db` that is a regular file. A keychain that refuses the old password and unlocks with the new one counts as already rotated, so a second run finishes a first one that stopped. When every keychain is on the new password the command replaces `keychain_pass` atomically, through a temporary file that is created with mode `600` before the password is written, and exits `0`; otherwise it leaves the file, prints the counts and exits `1`. It prints counts only; `--verbose` adds the keychain file names. An agent does not run it with `--apply`: changing the password is Role 1.0's action.

### Unit 2: The Dashboard Data Leaves the Tracked Page

- **Template.** The tracked page keeps its markup and scripts and gets an empty block, `const PROFILES_DATA = {};`. No code path writes to it.
- **State.** The folder `~/.d3nexus/quota_dashboard/` has mode `700`. `~/.d3nexus/quota_dashboard/profiles.json` is the cache and `~/.d3nexus/quota_dashboard/quota_dashboard.html` the rendered page. Both are written with mode `600` through a temporary file and an atomic rename, because the web server and a command-line refresh can write at the same time; the page is the template text with the data block replaced by a literal string replacement, so that no character of the data is read as a pattern.
- **Loader and writers.** `load_cached_profiles()` reads `profiles.json`, and its modification-time check moves to that file. The two write paths write `profiles.json` and then the rendered page. The lists of copies under plugin install paths, and the candidate that names a profile home, are deleted.
- **Web mode.** The handler serves the page it builds from the template and the cache at request time, so a new template shows without a refresh.
- **Skill.** `skills/check-quota/SKILL.md` embeds the rendered page by its absolute path, never with `~`, and tells the agent to render it first when it is missing.
- **Clean tree.** The entry for the page in `scripts/_bookkeeping_paths.py` is removed.
- **No import.** The data in an old page is a cache; it is rebuilt by the first refresh.

### Unit 3: Addresses at HEAD

- **Replacement by value.** A script that is part of the task, not of the kit, replaces each real-shaped address in every tracked file by an invented one on `example.com`, the same one everywhere, from a map that is kept under `/tmp` and deleted after the run. Tests that pair a profile directory name with an address keep the pairing.
- **Scope.** Code, tests, skill documents, `docs/` and the epic records under `.devtool/epic/`. After Unit 2 the dashboard page holds none.
- **Invented Gmail fixtures** also move to `example.com`, so that one rule can separate fixtures from accounts.
- **The audit script.** The literal address becomes `host_email()`, which reads `AGY_HOST_EMAIL` and then the first line of `~/.d3nexus/host_email`. With no value the check `host_email_bleed` reports `not configured` in the audit output, and the remediation branch that compares against the address does not run.
- **Documents in Vietnamese** are changed by the same script, by value. No agent opens them.

### Unit 4: A Check That Keeps Them Out

`d3nexus check-exposure` reads every tracked text file and exits `1` on a finding of rule E1 or E2.

- **E1, addresses.** Every token shaped like an e-mail address has a domain or an exact address listed in `scripts/exposure_allowlist.json`. The list starts with `example.com`, `example.org`, `example.net` and the exact technical addresses that the scan of `HEAD` shows to be public by nature.
- **E2, password.** No line passes a literal to the `-p` option of `security unlock-keychain`, `create-keychain` or `set-keychain-password`, and no line assigns a non-empty literal to a name that ends with `kc_pass` or `keychain_pass` in any case.
- **E3, profile names.** On a host that has profile homes, the check counts the tracked files that contain the name of a profile directory and prints one warning line. It never fails on E3 and prints nothing on a host without profile homes.
- **Output.** A finding is `path:line rule`. The matched text is never printed. Findings in Vietnamese documents are printed as one count unless `--mirrors` is given.
- **Wiring.** A new section of `scripts/verify.sh` runs the check, so `scripts/release.sh` runs it before a tag and a push.

### Unit 5: Review Records Name No Pool Profile

- **`Skipped`.** The tracked record holds one count per reason for pool profiles, for example `5 agy pool profiles (1 auth needed, 4 disabled)`. A skipped provider that is not a pool profile keeps its `provider: reason` text. The list per candidate stays in the terminal output and in the git-ignored log under `build/reviews/`.
- **`Profile`.** The tracked record holds `default`, or `pool` for a pool profile. The name is written to the git-ignored log. If the reader at `run_external_review.py:10176` needs the name, it takes it from the git-ignored runtime state.
- **Existing records** are not changed.
- **Backlog card.** The last task adds a card for replacing the profile names that tests and records already hold, with the count that rule E3 reports.

## Error Handling

- **Password file unreadable or too open**: ignored with one warning; the caller behaves as with no password.
- **Unlock fails with a configured password**: the profile is reported as locked, with the reason `keychain unlock failed`, and no secret read follows.
- **Rotation stops half-way**: the password file is unchanged, the exit code is `1`, and the next run with the same new password completes the rest.
- **State folder cannot be written**: the quota command prints the cards to the terminal and one warning; it does not fall back to the tracked page.
- **Template has no data block**: the render step fails with a message that names the template path. The cache file is still written.
- **Allowlist missing or not valid JSON**: the exposure check exits `2` with the reason, and `verify.sh` counts it as a failure.
- **Host address not configured**: the audit runs and reports the one check as `not configured`.

## Testing

- Unit tests for `read_keychain_pass()`: variable set, file only, file with open permissions, neither.
- A test for each script that no `security` call receives a password and no secret read runs when none is configured, with `subprocess.run` recorded.
- Rotation tests with `security` recorded: dry run, full success, a failure in the middle followed by a second run, wrong old password.
- Dashboard tests: a refresh writes the cache and the rendered page under a temporary `REAL_HOME` and leaves the template byte-identical; the handler serves the data without a rendered file.
- Exposure check tests in temporary git repositories: one finding per rule, the allowlist, the masked output, the count for Vietnamese documents.
- A test that runs the exposure check on the repository itself and expects exit `0`.
- A review-record test for the two fields.
- Every test that reaches an unlock sets `AGY_KEYCHAIN_PASS` to a fixture value or `REAL_HOME` to a temporary folder. No test reads a file under the real `~/.d3nexus/`.

## Existing Tests That Change

- `tests/test_asdl_account_block_and_companion_integration.py` sets `AGY_KEYCHAIN_PASS` and has a case for an empty value. The empty case also needs a `REAL_HOME` without a password file. Its addresses change with Unit 3.
- Six suites read or write the dashboard page or its data block: `tests/test_cqra_quota_ui.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_rsdh_quota_modal_stack.py`, `tests/test_runtime_sync_and_dashboard_hardening.py` and `tests/test_tdp_pool_quota_sync.py`. Those that assert on the markup keep reading the template; those that assert on data move to the state folder.
- `tests/test_mrtr_cross_family_routing_integration.py` and `tests/test_v142_review_contracts_and_title.py` assert on the `Skipped` field.
- `tests/test_g4t_verify_flags.py` compares the suite list of `scripts/verify.sh` with the test files on disk; each new test file is registered.
- Tests that mock `security` for the quota script and expect a secret read must configure a password first. The HLD lists them after a grep.

The HLD lists the exact assertions; this list is the result of the grep done for the spec.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2511 | resolved | |
| 2520 | resolved | |

## Dependencies and Risks

- **The old password stays in the public history.** Removing it from `HEAD` changes nothing until the password is rotated on each machine. The rotation is Role 1.0's action, after the epic lands.
- **Installed copies of the kit hold a modified dashboard page.** A checkout that ran the dashboard cannot fast-forward over the template change until the page is restored. The release notes carry the step; on this host the main checkout and the plugin clone need it.
- **The installed plugin stays at `1.47.0` until a release.** Sessions that run the kit from the plugin keep the old behaviour until then.
- **A session without a configured password loses quota data for locked profiles.** The reason is shown in place of the data.
- **A test could read the real password file.** The rule in Testing and a test that fails when `REAL_HOME` is the real home during an unlock guard against it.
- **False findings of rule E1.** Strings such as an SSH remote look like addresses. The allowlist is built from a scan of `HEAD`, and the HLD lists each exact entry.
- **Order with Epics B and C.** This epic changes `run_external_review.py` and `scripts/verify.sh`, which both later epics touch. It lands first, as decided on 2026-12-23.
- **Record wording read by tools.** The Auto-Triage step parses review records; the HLD confirms that no parser depends on the profile names in `Skipped`.

## Shared Contract Warnings

This repository has no `shared-contracts/` directory. No contract check applies.

## Non-Goals

- No rewrite of the git history and no force-push.
- No change of the keychain password itself by an agent, and no change to how a profile keychain is created.
- No hiding of the password from the process list while `security` runs; it is passed with `-p` as today.
- No removal of the copy of a profile's Claude credential into the host keychain and no change to the kit's own token refresh (the open part of observation 2528); both need a Claude login on the host home first.
- No replacement of profile directory names that tracked files already hold.
- No change to records of reviews that already ran.
- No check of what an `agy` worker changed after a run; that belongs to the dispatch epic.
- No change to the tasks dashboard.

## Shipped Announcement

The kit no longer carries the password of your profile keychains, a snapshot of your accounts, or real account addresses. Scripts read the password from a variable or from one private file in your home folder, and they report a profile as not configured instead of opening a password dialog when neither is set. The quota dashboard keeps its data in your home folder, so the page in the repository no longer changes when you refresh it. A new command changes the keychain password on every profile in one run; do this once on each machine, because the old password remains in the public history. Every verify run and every release now stops when a tracked file gains an address that is not an invented one or a password written into a command. Before you update a checkout that has run the dashboard, restore the dashboard page in it.

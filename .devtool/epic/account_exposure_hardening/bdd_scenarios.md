# Account Exposure Hardening — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "REAL_HOME" and "HOME", and "recorded" means that "subprocess.run" is replaced by a function that stores each command and returns the stated exit code. The variable "D3NEXUS_QUOTA_STATE_DIR" is removed from the environment unless the scenario sets it. A sample that a rule of the exposure check must flag is built by the test at run time from parts, so that no tracked file holds it.

## Happy Path (HP)

```gherkin
Scenario: [AEH-HP-01] [Tier C - Integration] the password is read from the private file and passed to one unlock call
Given the temporary home holds ".d3nexus/keychain_pass" with mode 600 and the single line "fixture-pass", "AGY_KEYCHAIN_PASS" is unset, and "security" is recorded with exit code 0
When "keychain_secret.read_keychain_pass()" and "keychain_secret.unlock_profile_keychain(<temporary home>/p.keychain-db)" run
Then the first call returns "fixture-pass", the second returns True, exactly one command is recorded, that command has the five elements "security", "unlock-keychain", "-p", the value "fixture-pass" and the keychain path in this order, and "keychain_secret.keychain_pass_path()" is a path under the temporary home

Scenario: [AEH-HP-02] [Tier C - Integration] keychain-rotate --apply changes every profile keychain and then replaces the password file
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass" and three regular files "antigravity_homes/<name>/Library/Keychains/<name>.keychain-db" for the names "prof_a", "prof_b" and "prof_c", the terminal prompt is replaced by a function that returns "new-pass" twice, and "security" is recorded with exit code 0
When "keychain_rotate.main(['--apply'])" runs
Then it returns 0, exactly three commands are recorded and each holds "set-keychain-password", the old value after "-o", the new value after "-p" and one of the three keychain paths, stdout contains the line "rotated=3 already=0 failed=0" and a line that starts with "updated ", the file ".d3nexus/keychain_pass" holds "new-pass" followed by a newline and has mode 600, and neither "old-pass" nor "new-pass" occurs in stdout or stderr

Scenario: [AEH-HP-03] [Tier C - Integration] a cache update writes the cache and the rendered page under the home folder and leaves the template alone
Given the temporary home is set as "agy_quota.REAL_HOME", the folder ".d3nexus/quota_dashboard" does not exist, and a file exists at the plugin copy path ".gemini/config/plugins/d3nexus/skills/check-quota/resources/dashboard/quota_dashboard.html" of the temporary home with the content "untouched"
When "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com', 'status': 'ACTIVE'})" runs
Then ".d3nexus/quota_dashboard/profiles.json" parses to a mapping whose key "prof_a" holds the email "user@example.com", ".d3nexus/quota_dashboard/quota_dashboard.html" contains the text "user@example.com", both files have mode 600, the folder ".d3nexus/quota_dashboard" has mode 700, the bytes of the tracked template "skills/check-quota/resources/dashboard/quota_dashboard.html" are equal before and after the call, the plugin copy still holds "untouched", "model_discovery.read_cached_quota_profiles()" and "tasks_server._load_cached_quota_profiles_map()" each return a mapping whose key "prof_a" holds the email "user@example.com", and with "refresh_session.REAL_HOME_DIR" set to the temporary home "refresh_session._default_dashboard_html_candidates()" returns the one path of the rendered page and "refresh_session._get_cached_profile_argon_mode('prof_a')" returns "none"

Scenario: [AEH-HP-04] [Tier C - Integration] the host owner's address comes from the variable or from the private file
Given "AGY_HOST_EMAIL" is set to "Owner@Example.com" in a first step, and in a second step it is unset while the temporary home holds ".d3nexus/host_email" with the line "owner@example.com"
When "audit_account_block.host_email()" runs in each step, and "audit_account_block._classify_oauth_token_row" runs for the profile "prof_a" with a token row whose decoded text contains "owner@example.com"
Then "host_email()" returns "owner@example.com" in both steps and the classification holds "host_email_bleed" equal to True

Scenario: [AEH-HP-05] [Tier C - Integration] check-exposure accepts a repository whose address-shaped tokens are all on the allowlist
Given a temporary git repository with three tracked text files that hold the tokens "user@example.com", "a@b.example", "admin:pw@db.internal" and "n@pytest.mark.skip", and the allowlist file of the kit
When "scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json" runs
Then the command exits 0 and the last line of stdout is "check-exposure: ok (3 files)"

Scenario: [AEH-HP-06] [Tier C - Integration] the skipped pool profiles of a review are summarised as counts per reason
Given the ledger entries "claude/default: SKIPPED (quota 5H 3%)", "agy/prof_a: SKIPPED (disabled)", "agy/prof_b: SKIPPED (disabled)" and "agy/prof_c: SKIPPED (auth needed: token missing)"
When "run_external_review.summarise_skipped_ledger" runs on them
Then it returns "claude/default: SKIPPED (quota 5H 3%); 3 agy pool profiles (2 disabled, 1 auth needed)" and the result does not contain "prof_"
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [AEH-EC-01] [Tier C - Integration] a password file that is too open, a symbolic link or owned by another user is ignored with one warning
Given "AGY_KEYCHAIN_PASS" is unset and the temporary home holds ".d3nexus/keychain_pass" in one of three states: a regular file with mode 640, a symbolic link to a regular file with mode 600, or a regular file with mode 600 while "os.getuid" is replaced by a function that returns another user id
When "keychain_secret.read_keychain_pass()" runs twice in each state
Then every call returns the empty string, stderr holds exactly one line that starts with "warning: ignoring " for each state, and that line ends with "readable by group or others" for the first state, "not a regular file" for the second and "not owned by the current user" for the third

Scenario: [AEH-EC-02] [Tier C - Integration] keychain-rotate without --apply counts regular keychain files only and changes nothing
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass", two regular profile keychain files, one profile whose keychain path is a symbolic link and one whose keychain path is a folder, "security" is recorded, and the terminal prompt is replaced by a function that fails the test when called
When "keychain_rotate.main([])" runs
Then it returns 0, stdout contains the line "would rotate 2 profile keychains (dry run; pass --apply to change them)", no command is recorded, and ".d3nexus/keychain_pass" still holds "old-pass"

Scenario: [AEH-EC-03] [Tier C - Integration] the state folder follows the override variable, and data that looks like markup or like a pattern is rendered unchanged
Given "D3NEXUS_QUOTA_STATE_DIR" is set to a folder under the test's temporary directory outside the temporary home, the temporary home is set as "agy_quota.REAL_HOME", and a profile entry whose "note" value is the text made of a closing script tag, a backslash followed by "g<1>", a backslash followed by "1" and a dollar sign followed by "1"
When "agy_quota.update_cached_profile('prof_a', <entry>)" runs
Then "profiles.json" and "quota_dashboard.html" exist in the folder of the variable, the temporary home holds no ".d3nexus/quota_dashboard", the closing script tag occurs in the rendered page as often as in the template, and the text between "const PROFILES_DATA = " and the first following line that is ";" or ends with "};" parses as JSON to a mapping whose key "prof_a" equals the entry

Scenario: [AEH-EC-04] [Tier C - Integration] every address in a tracked file is on a reserved domain and the synthetic fallback is composed, not written out
Given the tracked files of the repository whose names do not end with ".vi.md"
When each is searched for a token of the form local part, "@", domain
Then every token is on the domain "example.com", "example.net" or "example.org", or on a domain that ends with ".example", ".internal", ".invalid", ".local", ".localhost" or ".test", or is one of the three tokens "abc123@o1.ingest.sentry.io", "n@pytest.mark.skip" and "n@router.post", and "scripts/agy_quota.py" still contains the text that begins with a closing brace and continues "@gmail.com" exactly twice

Scenario: [AEH-EC-05] [Tier C - Integration] rule E2 flags a literal password in four spellings and nothing else
Given a temporary git repository with one tracked file that holds, one after another, seven samples that must be flagged (a shell command of "security unlock-keychain" with a quoted literal after "-p" and a keychain path after it, a shell command of "security set-keychain-password" with an unquoted literal after "-o" and a dollar variable after "-p", a Python list that names "create-keychain" and gives a string literal after "-p" on a later line, three assignments of a non-empty quoted literal to the names "KC_PASS", "kc_pass" and "AGY_KEYCHAIN_PASS", and a call of "os.environ.get" with the key "AGY_KEYCHAIN_PASS" and a non-empty quoted literal as its second argument) and eight samples that must not be flagged (a shell command that passes a dollar variable after "-p", one that passes a placeholder in angle brackets, a Python list that passes a variable name after "-p", a "mkdir -p" list with a string literal, an assignment from "os.environ.get" with one argument, a call of "os.getenv" with the key "AGY_KEYCHAIN_PASS" and a variable name as its second argument, an assignment to the name "keychain_pass_path", and an assignment of an empty literal to "kc_pass")
When "scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json" runs
Then the command exits 1, stdout holds exactly seven lines of the form "<file>:<line> E2" whose line numbers are the lines on which the seven flagged samples have their "-p", their "-o", their assignment or their call, and no flagged sample text occurs in stdout or stderr

Scenario: [AEH-EC-06] [Tier C - Integration] the summary handles an empty ledger, a ledger without pool profiles, a single profile and a reason that starts with a digit
Given the four ledgers: empty; "codex/default: SKIPPED (binary not found on PATH)" alone; "agy/prof_a: SKIPPED (leased)" alone; and "agy/prof_a: SKIPPED (5H 3% below 15%)" with "agy/prof_b: SKIPPED (exhausted)"
When "run_external_review.summarise_skipped_ledger" runs on each
Then the results are the empty string, "codex/default: SKIPPED (binary not found on PATH)", "1 agy pool profile (1 leased)" and "2 agy pool profiles (1 exhausted, 1 other)"
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [AEH-ST-01] [Tier C - Integration] the variable wins over the file, an empty variable falls back to the file, and no source gives the empty string
Given the temporary home holds ".d3nexus/keychain_pass" with mode 600 and the line "file-pass"
When "keychain_secret.read_keychain_pass()" runs with "AGY_KEYCHAIN_PASS" set to "env-pass", then with it set to the empty string, then after the file is deleted, and "keychain_secret.keychain_pass_path()" runs with "REAL_HOME" unset and "HOME" set to the temporary home
Then the three results are "env-pass", "file-pass" and the empty string, no line is written to stderr, and the path equals "<temporary home>/.d3nexus/keychain_pass"

Scenario: [AEH-ST-02] [Tier C - Integration] a rotation that stops half-way keeps the file and a second run completes it
Given the temporary home holds ".d3nexus/keychain_pass" with the line "old-pass" and the two profile keychains "prof_a" and "prof_b", the terminal prompt returns "new-pass", and in a first run "security" is recorded so that "set-keychain-password" exits 0 for "prof_a" and 1 for "prof_b" and "unlock-keychain" exits 1, while in a second run "set-keychain-password" exits 1 for "prof_a" and 0 for "prof_b" and "unlock-keychain" exits 0
When "keychain_rotate.main(['--apply'])" runs twice
Then the first run returns 1, prints "rotated=1 already=0 failed=1" and a line that starts with "kept ", and leaves "old-pass" in the file; the second run returns 0, prints "rotated=1 already=1 failed=0" and leaves "new-pass" in the file

Scenario: [AEH-ST-03] [Tier C - Integration] the served page follows the template and the cache without a rendered file
Given the temporary home is set as "agy_quota.REAL_HOME", "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com'})" has run, the rendered file is then deleted, and "agy_quota.dashboard_template_path" is replaced by a function that returns a copy of the template with the comment "<!-- v2 -->" added before the closing body tag
When "agy_quota.render_dashboard_html(agy_quota.load_cached_profiles())" runs
Then the result contains "<!-- v2 -->" and "user@example.com", the modification time of ".d3nexus/quota_dashboard/profiles.json" is unchanged by the call, and the rendered file is still absent

Scenario: [AEH-ST-04] [Tier C - Integration] without a configured host address the bleed check is off, says so once, and nothing is compared against an empty address
Given "AGY_HOST_EMAIL" is unset and the temporary home holds no ".d3nexus/host_email"
When "audit_account_block.host_email()", "audit_account_block._classify_oauth_token_row" for the profile "prof_a" with a token row whose decoded text contains "owner@example.com", "audit_account_block._evaluate_identity_state('user@example.com', 'user@example.com', False, <that classification>)" and "audit_account_block.host_email_notice()" run, the last one twice
Then "host_email()" returns the empty string, the classification holds "host_email_bleed" equal to False, the identity state is the pair (True, False), and "host_email_notice()" returns a line that starts with "host_email_bleed: not configured" the first time and the empty string the second time

Scenario: [AEH-ST-05] [Tier C - Integration] a profile name is a warning, an account address is a failure, and the fix clears it
Given the temporary home holds the folders "antigravity_homes/alphaprofile" and "antigravity_homes/beta", and a temporary git repository with two tracked files that contain the word "alphaprofile" and one that contains the word "beta"
When "scripts/check_exposure.py" runs on the repository, then again after a tracked file gained an address on the domain "gmail.com" on its third line, then again after that address was replaced by "user@example.com"
Then the first run exits 0 and prints the line "WARN E3 2 tracked files name a host profile directory", the second run exits 1 and prints one line of the form "<file>:3 E1", the third run exits 0, and neither "alphaprofile" nor the address on "gmail.com" occurs in the output of any run

Scenario: [AEH-ST-06] [Tier C - Integration] a recorded review round names the pool, and the profile name goes to the git-ignored log only
Given "run_external_review.record_profile_label" and "run_external_review.write_candidate_log" and a temporary repository root
When "record_profile_label" runs for ("agy", "prof_a"), ("agy", "default"), ("agy", None) and ("claude", "default"), and "write_candidate_log(<root>, 'principal', 'prof_a', ['agy/prof_b: SKIPPED (disabled)'])" runs
Then the four labels are "pool", "default", "default" and "default", exactly one file exists under "<root>/build/reviews/" whose name ends with ".candidates.log", and that file contains the lines "Profile: prof_a" and "agy/prof_b: SKIPPED (disabled)"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [AEH-AR-01] [Tier C - Integration] no script holds the password constant and every unlock goes through the helper
Given the files "scripts/agy_quota.py", "skills/refresh-session/resources/scripts/refresh_session.py", "skills/audit-account-block/resources/scripts/audit_account_block.py", "scripts/remediate_profiles.py" and "skills/audit-account-block/references/profile-isolation-and-remediation.md" of the repository
When their text is read
Then none of the five contains "KC_PASS", each of the four scripts contains "unlock_profile_keychain(" and none of them contains the quoted word "unlock-keychain", and the reference document contains "AGY_KEYCHAIN_PASS" and ".d3nexus/keychain_pass"

Scenario: [AEH-AR-02] [Tier C - Integration] the rotation command is registered and creates its temporary file private before it writes
Given "bin/d3nexus" of the repository, and the fixture of AEH-HP-02 with "os.open" wrapped so that each call is stored
When the "SUBCOMMANDS" table is read and "keychain_rotate.main(['--apply', '--verbose'])" runs
Then "SUBCOMMANDS['keychain-rotate']" equals "scripts/keychain_rotate.py", the keys of the table are in alphabetical order, every stored "os.open" call for a path under ".d3nexus" that creates a file passes the mode 0o600, stdout holds one line "rotated <name>.keychain-db" for each of the three profiles, and neither password occurs in stdout or stderr

Scenario: [AEH-AR-03] [Tier C - Integration] the tracked page is an empty template, the clean-tree exemption is gone and the skill embeds the page in the home folder
Given the files "skills/check-quota/resources/dashboard/quota_dashboard.html", "scripts/_bookkeeping_paths.py", "scripts/agy_quota.py" and "skills/check-quota/SKILL.md" of the repository
When their text is read and "_bookkeeping_paths.ALWAYS_EXEMPT" is imported
Then the page contains the line "const PROFILES_DATA = {};" exactly once and no token of the form local part, "@", domain; "ALWAYS_EXEMPT" equals the one-element tuple (".devtool/state",); "scripts/agy_quota.py" contains neither "sync_copies" nor "antigravity/brain"; and the skill contains ".d3nexus/quota_dashboard/quota_dashboard.html" and "--render-dashboard" and contains neither "<skill_dir>/resources/dashboard/quota_dashboard.html" nor "file://~"

Scenario: [AEH-AR-04] [Tier C - Integration] the documents in Vietnamese hold no address on an account domain, counted without naming them
Given the tracked files of the repository whose names end with ".vi.md"
When each is searched for a token of the form local part, "@", domain
Then the count of tokens whose domain is not "example.com", "example.net" or "example.org" and does not end with ".example", ".internal", ".invalid", ".local", ".localhost" or ".test" is 0, and the assertion message of the test holds that count only

Scenario: [AEH-AR-05] [Tier C - Integration] the kit passes its own check, the command is registered and the allowlist holds the agreed entries
Given the repository of the kit, "bin/d3nexus" and "scripts/exposure_allowlist.json"
When "scripts/check_exposure.py" runs on the repository, the "SUBCOMMANDS" table is read and the allowlist is parsed
Then the command exits 0 and its last stdout line starts with "check-exposure: ok", "SUBCOMMANDS['check-exposure']" equals "scripts/check_exposure.py", and the allowlist is the mapping with "version" 1, "domains" equal to ["example.com", "example.net", "example.org"], "suffixes" equal to [".example", ".internal", ".invalid", ".local", ".localhost", ".test"] and "exact" equal to ["abc123@o1.ingest.sentry.io", "n@pytest.mark.skip", "n@router.post"]

Scenario: [AEH-AR-06] [Tier C - Integration] section 63 of the verify script lists the six suites, the skills describe the two record fields, and the table of this epic parses
Given "scripts/verify.sh", "skills/cross-model-review/SKILL.md", "skills/principal-review/SKILL.md" and ".devtool/epic/account_exposure_hardening/account_exposure_hardening.md" of the repository
When the entries of section "63", the two skills and the section "Observations Addressed" of the HLD are read
Then section "63" lists exactly the six files "tests/test_aeh_*_integration.py" that exist on disk, each of the two skills contains "- **Profile**: default|pool" and does not contain "- **Profile**: <profile>", and "observation_log_tools.parse_observations_addressed" returns the resolved ids (2511, 2520) for the HLD
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [AEH-FR-01] [Tier C - Integration] a keychain that stays locked is not read and its profile is not handed to the agy CLI
Given the temporary home holds the regular file "antigravity_homes/prof_a/Library/Keychains/prof_a.keychain-db" and is set as "agy_quota.REAL_HOME", every command is recorded, and two cases: "AGY_KEYCHAIN_PASS" is unset and the temporary home holds no ".d3nexus/keychain_pass" while "security" exits 0; "AGY_KEYCHAIN_PASS" is set to "fixture-pass" while "security unlock-keychain" exits 1 and every other "security" command exits 0
When "agy_quota.read_antigravity_oauth_record('prof_a')", "agy_quota.fetch_quota_for_profile('prof_a')", "audit_account_block._resolve_profile_primary_email(<temporary home>/antigravity_homes/prof_a, 'prof_a')" and "model_discovery._default_agy_scanner('prof_a', real_home=<temporary home>)" run in each case
Then in both cases no recorded command contains both "find-generic-password" and one of "-w" and "-g", no recorded command starts with "agy_quota.AGY_BIN", the second call returns a mapping with "success" False and "status" "AUTH NEEDED", the third call returns None, and the fourth call raises RuntimeError whose text contains the "error" text of the same case; in the first case no recorded command contains "unlock-keychain", the "error" of the mapping is "keychain password not configured" and stderr holds exactly one line that starts with "warning: keychain password not configured"; in the second case the "error" is "keychain unlock failed"

Scenario: [AEH-FR-02] [Tier C - Integration] keychain-rotate refuses a missing current password and three kinds of bad new password
Given the temporary home with two profile keychains, "security" recorded, and four cases: no ".d3nexus/keychain_pass" and "AGY_KEYCHAIN_PASS" unset; the file holds "old-pass" and the prompt returns "new-pass" then "other-pass"; the prompt returns the empty string twice; the prompt returns "old-pass" twice
When "keychain_rotate.main(['--apply'])" runs in each case
Then every run returns 2 and records no command, stderr contains "error: no current keychain password" in the first case, "error: the new passwords do not match" in the second, "error: the new password is empty" in the third and "error: the new password equals the current one" in the fourth, and the file is unchanged in the last three cases

Scenario: [AEH-FR-03] [Tier C - Integration] a broken template, a broken cache and an unwritable state folder are reported and never touch the tracked page
Given the temporary home is set as "agy_quota.REAL_HOME" and three cases: "agy_quota.dashboard_template_path" returns a copy of the template without the line "const PROFILES_DATA = {};"; ".d3nexus/quota_dashboard/profiles.json" holds the text "{not json"; the folder ".d3nexus/quota_dashboard" has mode 500
When "agy_quota.render_dashboard_html({})" runs in the first case, "agy_quota.load_cached_profiles()" in the second and "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com'})" in the third
Then the first call raises "RuntimeError" with a message that contains "PROFILES_DATA" and the path of the copy, the second returns a mapping without the key "prof_a", the third returns without an exception and stderr holds a line that starts with "warning: quota dashboard state not written", and the bytes of the tracked template are equal before and after the three calls

Scenario: [AEH-FR-04] [Tier C - Integration] a host address without an at sign is ignored with one warning
Given two cases: "AGY_HOST_EMAIL" is set to "owner-at-example"; "AGY_HOST_EMAIL" is unset and the temporary home holds ".d3nexus/host_email" with the line "not an address"
When "audit_account_block.host_email()" runs twice in each case
Then every call returns the empty string and stderr holds exactly one line for each case that starts with "warning: ignoring host address" and ends with "not an address"

Scenario: [AEH-FR-05] [Tier C - Integration] check-exposure stops on a missing or broken allowlist and outside a git repository, skips binary files and names no Vietnamese document unless asked
Given a temporary git repository with a tracked binary file that holds a NUL byte and an address on the domain "gmail.com", and a tracked file "notes.vi.md" whose first line holds an address on the domain "gmail.com"
When "scripts/check_exposure.py" runs with "--allowlist" set to a path that does not exist, then to a file that holds "{not json", then with the allowlist of the kit and "--root" set to a folder that is not a git repository, then on the repository with the allowlist of the kit, and then once more with "--mirrors"
Then the first three runs exit 2 and stderr starts with "error: allowlist" in the first two and with "error: not a git repository" in the third, the fourth run exits 1 and prints "1 findings in Vietnamese documents (run with --mirrors to list)" and no line that contains "notes.vi.md" or the name of the binary file, and the fifth run exits 1 and prints the line "notes.vi.md:1 E1"

Scenario: [AEH-FR-06] [Tier C - Integration] a malformed pool entry is counted and its profile name is not written
Given the ledger entries "agy/prof_a SKIPPED" and "agy/prof_b: FAILED (timeout after 600s)" and "kiro/default: SKIPPED (credits 2.0 below 15.0)"
When "run_external_review.summarise_skipped_ledger" runs on them
Then it returns "kiro/default: SKIPPED (credits 2.0 below 15.0); 2 agy pool profiles (1 other, 1 timeout after)" and the result contains neither "prof_a" nor "prof_b"
```

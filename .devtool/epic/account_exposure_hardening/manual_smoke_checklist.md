# Manual Smoke Walkthrough Checklist: Account Exposure Hardening

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "keychain_secret.read_keychain_pass()" and "keychain_secret.unlock_profile_keychain(<temporary home>/p.keychain-db)" run | the first call returns "fixture-pass", the second returns True, exactly one command is recorded, that command has the five elements "security", "unlock-keychain", "-p", the value "fixture-pass" and the keychain path in this order, and "keychain_secret.keychain_pass_path()" is a path under the temporary home |
| 2 | CLI / Workspace Root | "keychain_rotate.main(['--apply'])" runs | it returns 0, exactly three commands are recorded and each holds "set-keychain-password", the old value after "-o", the new value after "-p" and one of the three keychain paths, stdout contains the line "rotated=3 already=0 failed=0" and a line that starts with "updated ", the file ".d3nexus/keychain_pass" holds "new-pass" followed by a newline and has mode 600, and neither "old-pass" nor "new-pass" occurs in stdout or stderr |
| 3 | Web Preview UI | "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com', 'status': 'ACTIVE'})" runs | ".d3nexus/quota_dashboard/profiles.json" parses to a mapping whose key "prof_a" holds the email "user@example.com", ".d3nexus/quota_dashboard/quota_dashboard.html" contains the text "user@example.com", both files have mode 600, the folder ".d3nexus/quota_dashboard" has mode 700, the bytes of the tracked template "skills/check-quota/resources/dashboard/quota_dashboard.html" are equal before and after the call, the plugin copy still holds "untouched", "model_discovery.read_cached_quota_profiles()" and "tasks_server._load_cached_quota_profiles_map()" each return a mapping whose key "prof_a" holds the email "user@example.com", and with "refresh_session.REAL_HOME_DIR" set to the temporary home "refresh_session._default_dashboard_html_candidates()" returns the one path of the rendered page and "refresh_session._get_cached_profile_argon_mode('prof_a')" returns "none" |
| 4 | CLI / Workspace Root | "audit_account_block.host_email()" runs in each step, and "audit_account_block._classify_oauth_token_row" runs for the profile "prof_a" with a token row whose decoded text contains "owner@example.com" | "host_email()" returns "owner@example.com" in both steps and the classification holds "host_email_bleed" equal to True |
| 5 | `scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json` | "scripts/check_exposure.py --root <repository> --allowlist scripts/exposure_allowlist.json" runs | the command exits 0 and the last line of stdout is "check-exposure: ok (3 files)" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

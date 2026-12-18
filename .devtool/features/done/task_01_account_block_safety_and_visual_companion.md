---
id: "task_01_account_block_safety_and_visual_companion"
status: "done"
priority: "high"
assignee: null
epic: "account_safety_doc_linter_and_shared_contracts"
dueDate: null
created: "2026-12-18T10:55:00+07:00"
modified: "2026-12-18T05:35:16Z"
completedAt: "2026-12-18T05:35:16Z"
labels: ["security", "concurrency", "feature"]
order: "a01"
review_tier: "full"
---

# Task 01: Harden Account-Block Trajectory Ownership, Headless Keychain OAuth Parity, Binary Allowlist Fencing, and Visual Companion Daemon Lifecycle

Epic: [account_safety_doc_linter_and_shared_contracts](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)

## Requirement Analysis

Resolve six multi-profile account-safety and Visual Companion daemon lifecycle defects (`Obs 2061, 2062, 0051, 0040, 2316, 2425`; `LCD-1`):

1. **Native `.pb` trajectory ownership & `> 0` foreign-trajectory report rendering (`Obs 2061, 0040`)**: Update `collect_profile_local_conversations(p_dir: str)` in `skills/audit-account-block/resources/scripts/audit_account_block.py` (`L304-L317`) to accept `f.endswith((".db", ".pb"))` across all six `NATIVE_CONV_REL_DIRS` so `--audit` and `--fix` preserve native `<uuid>.pb` summary rows in `conversation_summaries.db` and valid `agyhub_summaries_proto.pb` caches; in `print_audit_report(report)` (`L1063-L1066`), gate `f"{data['stale_conversation_count']} foreign trajectories"` strictly on `data["stale_conversation_count"] > 0` while keeping non-UUID corrupt `.pb` detection in `is_proto_summaries_stale()` green (`test_audit_account_block.py:192-215`).
2. **Headless Keychain `signedOut` OAuth sentinel disambiguation & cross-profile mismatch parity (`Obs 2062`, `LCD-1`)**: Add `_resolve_profile_primary_email(p_dir: str, profile_name: str) -> str | None` reading `.gemini/jetski-standalone-oauth-token` first, then checking public item attributes on physical `Library/Keychains/<profile_name>.keychain-db` via `security find-generic-password -s gemini <kc_path>` (no `-w`/`-g`, `stdin=subprocess.DEVNULL, timeout=2`), running `security unlock-keychain -p <kc_pass> <kc_path>` unconditionally before any secret read (never trusting `show-keychain-info`), and returning `None` immediately **without** calling `find-generic-password -w` if `kc_pass` is unset or `unlock-keychain -p` fails (eliminating macOS `SecurityAgent` GUI modals in both `audit_profile` and `remediate_single_profile` `L841-L844`). Replace `_has_signed_out_or_bleed_token` with `_classify_oauth_token_row` + `has_verified_isolated_identity` so benign `authStateWithContextSentinelKey` (`"state":"signedOut"`) rows on verified isolated profiles stay `CLEAN` and survive `--fix`, while host email bleed, cross-profile Keychain-vs-`state.vscdb` email mismatches, and unauthenticated `signedOut` rows (`test_audit_account_block.py:315-330`) flag `identity_bleed == True` and are remediated.
3. **Executable-only Antigravity binary allowlist process fencing (`Obs 0051`, `LCD-1`)**: Add `_extract_executable_and_args(command_line: str) -> tuple[str, list[str]]`, `ANTIGRAVITY_APP_BUNDLE_MARKERS`, `_ANTIGRAVITY_TRUSTED_EXE_RE`, `ANTIGRAVITY_BINARY_ALLOWLIST`, `_FALLBACK_PROTECTED_SUBSTRINGS`, and `is_antigravity_profile_process(command_line: str, profile_name: str) -> bool` validating **executable identity separately from `argv[1:]` arguments** with exact profile-boundary matching (`tran` never matches `trananh`) and fail-closed empty-`ps` behavior in `terminate_profile_processes()`, sparing Docker/hypervisors, `python3` jobs logging under `.gemini/antigravity/`, and third-party LSPs (`yaml-language-server` opening `.gemini/antigravity/*.yaml`, `dart language-server`). Update `skills/audit-account-block/references/profile-isolation-and-remediation.md` (`L54-L75`, `L160-L166`).
4. **Visual Companion `ANTIGRAVITY_AGENT` auto-foreground & `BRAINSTORM_OWNER_PID` lifecycle (`Obs 2316, 2425`)**: Update `skills/dev-brainstorming/scripts/start-server.sh` (`L62-L75`, `L105-L120`) to auto-enable `FOREGROUND="true"` when `ANTIGRAVITY_AGENT` is non-empty (unless `--background` is passed), preserve caller-supplied `BRAINSTORM_OWNER_PID` via `${BRAINSTORM_OWNER_PID+x}` (including empty `""`), and set `OWNER_PID=""` in `--foreground` mode (falling back to `""` rather than ephemeral `$PPID` or `1` when background `ppid <= 1`). Document the Antigravity `run_command(..., IsDaemon=true)` + `--foreground` workflow in `skills/dev-brainstorming/visual-companion.md` (`L50-L70`).

## Files

Allowed files:
- `skills/audit-account-block/resources/scripts/audit_account_block.py`
- `skills/audit-account-block/references/profile-isolation-and-remediation.md`
- `skills/dev-brainstorming/scripts/start-server.sh`
- `skills/dev-brainstorming/visual-companion.md`
- `tests/test_asdl_account_block_and_companion_integration.py` (new)

Read-only context:
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `skills/audit-account-block/resources/scripts/test_audit_account_block.py`
- `scripts/remediate_profiles.py`
- `skills/dev-brainstorming/scripts/server.cjs`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Checking unencrypted item attributes without `-w`/`-g` and requiring `security unlock-keychain -p <kc_pass>` to succeed unconditionally before any `-w` secret lookup (`LCD-1`) avoids `show-keychain-info` (`SecKeychainCopySettings`) false-unlocked positives and prevents lingering macOS `SecurityAgent` password dialogs across 27+ profiles.
- Snapshot `.devtool/state/` excluding `("quality_active.json", ".quality_active.lock", "*.lock", "*.tmp")` in `ASDL-HP-01` so background quality heartbeats never cause false live-store sentinel failures.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/audit-account-block/resources/scripts/audit_account_block.py` (`1152` lines): `terminate_profile_processes` (`L125-L160`), `_has_signed_out_or_bleed_token` (`L241-L255`), `collect_profile_local_conversations` (`L304-L317`), `audit_profile` (`L408-L483`, `L529-L535`), `remediate_single_profile` (`L740-L770`, `L815-L862`), `print_audit_report` (`L1060-L1070`), and new `_extract_executable_and_args`, `ANTIGRAVITY_APP_BUNDLE_MARKERS`, `_ANTIGRAVITY_TRUSTED_EXE_RE`, `ANTIGRAVITY_BINARY_ALLOWLIST`, `_FALLBACK_PROTECTED_SUBSTRINGS`, `is_antigravity_profile_process`, `_resolve_profile_primary_email`, and `_classify_oauth_token_row`.
  - `skills/audit-account-block/references/profile-isolation-and-remediation.md` (`187` lines): Rule 2.1 (`L54-L61`), Rule 2.2 (`L63-L75`), and Section 3 (`L160-L166`).
  - `skills/dev-brainstorming/scripts/start-server.sh` (`151` lines): auto-foreground harness check (`L62-L75`) and `OWNER_PID` / `BRAINSTORM_OWNER_PID` handling (`L105-L120`).
  - `skills/dev-brainstorming/visual-companion.md` (`265` lines): `## Starting a Session` (`L50-L70`).
- **Downstream Callers**: `skills/audit-account-block/resources/scripts/test_audit_account_block.py`, `scripts/remediate_profiles.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `collect_profile_local_conversations`, `_resolve_profile_primary_email`, `_classify_oauth_token_row`, `is_antigravity_profile_process`, `terminate_profile_processes`, and `start-server.sh` foreground/owner-PID branches.

### BDD SCENARIOS

Covers: ASDL-HP-01, ASDL-EC-01, ASDL-ST-01, ASDL-AR-01, ASDL-FR-01

```gherkin
Scenario: [ASDL-HP-01] [Tier C - Integration] audit_account_block preserves native .pb conversation trajectories across --audit and --fix, suppresses 0 foreign trajectories labels, and keeps live stores untouched
Given an isolated "tmp_path" profile directory containing native "<uuid_pb>.pb" and "<uuid_db>.db" conversation files under ".gemini/antigravity/conversations/", matching rows in "conversation_summaries.db", and an "agyhub_summaries_proto.pb" blob, plus a second profile with 0 stale SQLite conversations and a non-UUID "agyhub_summaries_proto.pb" blob, alongside a pre-run snapshot of the checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", and "*.tmp"
When "audit_account_block.collect_profile_local_conversations()", "audit_profile()", "remediate_single_profile()", and "print_audit_report()" execute against those isolated profiles
Then both "<uuid_pb>" and "<uuid_db>" are retained in "local_convs", the first profile reports "stale_conversation_count == 0" and "stale_proto_summaries == False" and retains both SQLite summary rows and "agyhub_summaries_proto.pb" after "--fix", the second profile prints "Stale proto cache (agyhub_summaries_proto.pb)" without printing "0 foreign trajectories", and the post-run ".devtool/state/" snapshot excluding heartbeat and lock files matches the pre-run snapshot byte-for-byte

Scenario: [ASDL-EC-01] [Tier C - Integration] audit_account_block exempts benign authStateWithContextSentinelKey signedOut rows on verified isolated profiles while catching host bleed, cross-profile mismatches, and unauthenticated signedOut tokens
Given four isolated "tmp_path" profiles: (A) "trananh" with "lastLoginUsername == 'trananh@gmail.com'", matching ".gemini/jetski-standalone-oauth-token" ("id_token_email == 'trananh@gmail.com'"), and base64 "authStateWithContextSentinelKey" containing "\"state\":\"signedOut\""; (B) "unauth" with base64 "signedOut" in "oauthToken" and no "lastLoginUsername" or "antigravity.authSync"; (C) "mismatch" with "lastLoginUsername == 'alice@gmail.com'" and primary email "'bob@gmail.com'"; and (D) "bleed" with "danhdue@gmail.com" inside "oauthToken"
When "audit_profile()" and "remediate_single_profile()" evaluate profiles A, B, C, and D
Then profile A reports "identity_bleed == False" and "--fix" preserves its benign sentinel row, whereas profiles B, C, and D each report "identity_bleed == True", and "--fix" repairs profile C's "lastLoginUsername" to "'bob@gmail.com'" and purges the bleeding "oauthToken" rows on B and D

Scenario: [ASDL-ST-01] [Tier C - Integration] Visual Companion start-server.sh auto-enables foreground under ANTIGRAVITY_AGENT, preserves explicit BRAINSTORM_OWNER_PID overrides, and clears owner PID in foreground mode
Given a temporary project directory and a stub "node" executable on "PATH" that records its received arguments and "BRAINSTORM_OWNER_PID" environment variable before exiting 0
When "start-server.sh --project-dir <proj>" executes under (1) "ANTIGRAVITY_AGENT=1" with "BRAINSTORM_OWNER_PID" unset, (2) "--foreground" with "ANTIGRAVITY_AGENT" unset and "BRAINSTORM_OWNER_PID" unset, (3) "--foreground" with explicit "BRAINSTORM_OWNER_PID=42424", and (4) explicit "BRAINSTORM_OWNER_PID=''" in background mode
Then cases (1) and (2) both run synchronously in foreground mode passing "BRAINSTORM_OWNER_PID == ''" to "node", case (3) preserves "BRAINSTORM_OWNER_PID == '42424'", and case (4) preserves empty "BRAINSTORM_OWNER_PID == ''" without overwriting it from "ps -o ppid="

Scenario: [ASDL-AR-01] [Tier C - Integration] is_antigravity_profile_process and terminate_profile_processes validate executable identity separately from arguments, enforce exact profile boundaries, and spare Docker VMs, Python jobs, and third-party LSPs
Given candidate command lines targeting profile "tran": (1) "/Applications/Antigravity.app/Contents/Resources/app/extensions/antigravity/bin/language_server_macos_arm --user-data-dir /tmp/antigravity_homes/tran", (2) "/opt/profiles/demo/.gemini/antigravity/bin/language_server --profile /tmp/antigravity_homes/tran", (3) "/opt/homebrew/bin/yaml-language-server --stdio /tmp/antigravity_homes/tran/.gemini/antigravity/project.yaml", (4) "python3 /opt/scripts/worker.py --log /tmp/antigravity_homes/tran/.gemini/antigravity/daemon.log", (5) "dart language-server --client-id=vscode /tmp/antigravity_homes/tran/app", (6) "com.docker.virtualization --disk /tmp/antigravity_homes/tran/Docker.raw", and (7) "/Applications/Antigravity.app/Contents/MacOS/Electron --user-data-dir /tmp/antigravity_homes/trananh"
When "audit_account_block.is_antigravity_profile_process(cmd, 'tran')" and "terminate_profile_processes('tran')" (with mocked "pgrep", "ps", and "os.kill") evaluate those processes
Then only genuine Antigravity executables (1) and (2) return "True" and receive "SIGKILL", while "yaml-language-server" opening a ".gemini/antigravity" path (3), "python3" logging under ".gemini/antigravity" (4), "dart language-server" (5), Docker VM (6), and prefix-overlapping sibling profile "trananh" (7) all return "False" and receive zero signals

Scenario: [ASDL-FR-01] [Tier C - Integration] _resolve_profile_primary_email runs unlock-keychain -p unconditionally before any -w secret read even if show-keychain-info succeeds on a locked keychain, and terminate_profile_processes fails closed on empty ps lookup
Given an isolated "tmp_path" profile with no jetski token file and a physical "Library/Keychains/locked_prof.keychain-db" file where mocked "security show-keychain-info" and metadata-only "security find-generic-password -s gemini <kc>" exit 0 on the locked keychain while "security unlock-keychain -p" exits 1 (plus a relock/access-denial case where "-w" exits 36), alongside a mocked "pgrep" PID whose "ps -p <pid> -o command=" lookup returns empty stdout
When "audit_account_block._resolve_profile_primary_email()" and "terminate_profile_processes()" execute
Then "_resolve_profile_primary_email()" never skips "unlock-keychain -p" based on "show-keychain-info", invokes "security unlock-keychain" strictly with "-p", invokes secret-reading "find-generic-password ... -w" 0 times when "unlock-keychain -p" exits 1 (and returns "None" quietly when "-w" fails after relock), and "terminate_profile_processes()" sends 0 "SIGKILL" signals to the empty-command PID
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_account_block_and_companion_integration.py::test_asdl_hp_01_pb_conversations_preserved_and_zero_foreign_suppressed` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_account_block_and_companion_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/audit-account-block/resources/scripts/test_audit_account_block.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/audit-account-block/resources/scripts/audit_account_block.py tests/test_asdl_account_block_and_companion_integration.py && ruff format --check tests/test_asdl_account_block_and_companion_integration.py && mypy skills/audit-account-block/resources/scripts/audit_account_block.py tests/test_asdl_account_block_and_companion_integration.py --ignore-missing-imports --follow-imports=silent && bash -n skills/dev-brainstorming/scripts/start-server.sh` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/asdl-task-01.xml tests/test_asdl_account_block_and_companion_integration.py` | exit 0; results build/test-results/asdl-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py`, `L125-L160`, `L241-L255`, `L304-L317`, `L408-L483`, `L529-L535`, `L740-L862`, `L1060-L1070`, `LCD-1`)**:
  - Preserve every symbol and signature imported by `scripts/remediate_profiles.py:26-34` (`terminate_profile_processes(profile_name: str) -> tuple[list[int], bool]`, `collect_profile_local_conversations`, `is_proto_summaries_stale`, `is_valid_profile_dir`, `find_absolute_symlinks`, `find_rogue_symlinks`, `convert_symlinks_to_relative`).
  - In `collect_profile_local_conversations(p_dir: str) -> set[str]` (`L304-L317`), change `if f.endswith(".db"):` to `if f.endswith((".db", ".pb")): local_convs.add(f[:-3])`.
  - In `print_audit_report(report: dict)` (`L1063-L1066`), change `if data["vulnerabilities"]["stale_trajectories"]:` to `if data["stale_conversation_count"] > 0:` before appending `f"{data['stale_conversation_count']} foreign trajectories"`.
  - Implement `_resolve_profile_primary_email(p_dir: str, profile_name: str) -> str | None`:
    1. Inspect `os.path.join(p_dir, ".gemini", "jetski-standalone-oauth-token")` (`id_token_email`) first and return stripped email if present.
    2. Else if `profile_name not in ("danhdue", "default")` and `kc_path = os.path.join(p_dir, "Library", "Keychains", f"{profile_name}.keychain-db")` is a physical non-symlink file: do **not** use `security show-keychain-info` to skip unlocking (`SecKeychainCopySettings` succeeds even on locked keychains). First verify unencrypted item-attribute presence via `subprocess.run(["security", "find-generic-password", "-s", "gemini", kc_path], stdin=subprocess.DEVNULL, capture_output=True, timeout=2)` (no `-w`/`-g`; return `None` if `returncode != 0`). Next read `kc_pass = os.environ.get("AGY_KEYCHAIN_PASS", KC_PASS)`; if `not kc_pass`, return `None`; run `subprocess.run(["security", "unlock-keychain", "-p", kc_pass, kc_path], stdin=subprocess.DEVNULL, capture_output=True, timeout=2)` **unconditionally** and return `None` immediately (without calling `-w`) if `returncode != 0`. Once unlocked (`returncode == 0`), run `["security", "find-generic-password", "-s", "gemini", "-a", "antigravity", "-w", kc_path]` (fallback `["security", "find-generic-password", "-s", "gemini", "-w", kc_path]`, `stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2`) and decode `go-keyring-base64:` JSON `id_token_email`, returning `None` quietly on relock or access-denial errors.
  - Implement `_classify_oauth_token_row(raw_val: str, profile_name: str) -> dict[str, bool]` returning `{"host_email_bleed": ..., "has_signed_out": ..., "is_context_sentinel": ...}` across `raw_val` and base64-decoded UTF-8 text (also scanning embedded base64 tokens when `raw_val` prefixes a key like `authStateWithContextSentinelKey` or JSON wrapper). Keep `_has_signed_out_or_bleed_token` as a thin compatibility wrapper if called by internal tests, or route `audit_profile` (`L448-L483`) and `remediate_single_profile` (`L815-L862`) through `_classify_oauth_token_row` + `_resolve_profile_primary_email` + `has_verified_isolated_identity`.
  - Implement `_extract_executable_and_args(command_line: str) -> tuple[str, list[str]]` extracting `exe_path` separately from `argv[1:]` (matching unquoted macOS `.app` bundle prefixes `r"^(/[^\"']*?\.(?:app|App)/Contents/(?:MacOS|Frameworks|Resources)/[^\s\"']+)(?:\s+(.*))?$"` first, then `shlex.split(command_line, posix=True)` with whitespace fallback). Define `ANTIGRAVITY_APP_BUNDLE_MARKERS = ("/antigravity ide.app/contents/", "/antigravity.app/contents/")`, `_ANTIGRAVITY_TRUSTED_EXE_RE = re.compile(r"(?:^|/)(?:language_server_(?:macos|linux)(?:_[a-z0-9_]+)?)$|(?:^|/)(?:\.gemini/antigravity|\.gemini/bin|\.antigravity(?:-ide|-cli)?|antigravity[^/]*)/(?:[^\s/]*/)*(?:agy|jetski|language_server(?:_[a-z0-9_]+)?)$", re.IGNORECASE)`, `ANTIGRAVITY_BINARY_ALLOWLIST`, `_FALLBACK_PROTECTED_SUBSTRINGS = ("com.docker.", "docker.app", "docker desktop", "docker.raw", "com.apple.virtualization", "virtualization.framework", "qemu-system", "colima", "orbstack", "containerd", "vpnkit", "lima")`, and `is_antigravity_profile_process(command_line: str, profile_name: str) -> bool` (validating `exe_path` only for binary identity, never `argv[1:]`).
- **Source (`skills/dev-brainstorming/scripts/start-server.sh`, `L62-L75`, `L105-L120`, & `visual-companion.md`, `L50-L70`)**:
  - Auto-enable `FOREGROUND="true"` when `[[ -n "${ANTIGRAVITY_AGENT:-}" && "$FOREGROUND" != "true" && "$FORCE_BACKGROUND" != "true" ]]`.
  - If `[[ "${BRAINSTORM_OWNER_PID+x}" == "x" ]]`, set `OWNER_PID="$BRAINSTORM_OWNER_PID"`; else if `[[ "$FOREGROUND" == "true" ]]`, set `OWNER_PID=""`; else resolve `OWNER_PID="$(ps -o ppid= -p "$PPID" 2>/dev/null | tr -d ' ')"` and set `OWNER_PID=""` whenever empty, non-numeric, or `<= 1`.

## Definition of Done

- [x] `collect_profile_local_conversations()` preserves native `.pb` and `.db` trajectories across `--audit` and `--fix`, and `print_audit_report()` suppresses `"0 foreign trajectories"` when `stale_conversation_count == 0` (V2, V3) — exit 0, 34 integration passed, 14 regression passed
- [x] `_resolve_profile_primary_email()` runs `unlock-keychain -p` unconditionally before any `-w` secret lookup (never relying on `show-keychain-info`) and never calls `find-generic-password -w` when locked, while benign `authStateWithContextSentinelKey` (`signedOut`) rows stay `CLEAN` on verified isolated profiles and host bleed, cross-profile mismatches, and unauthenticated `signedOut` rows flag `identity_bleed == True` (V2, V3) — exit 0, 34 integration passed, 14 regression passed
- [x] `is_antigravity_profile_process()`, `terminate_profile_processes()`, and `profile-isolation-and-remediation.md` validate executable identity separately from `argv[1:]` arguments and enforce exact profile boundaries sparing Docker VMs, `python3` jobs, and third-party LSPs (V2, V3) — exit 0, 34 integration passed, 14 regression passed, check_document 0 findings
- [x] `start-server.sh` and `visual-companion.md` support `ANTIGRAVITY_AGENT` auto-foregrounding and clean `BRAINSTORM_OWNER_PID` handling, and `ruff check`, `ruff format --check`, `mypy`, and `bash -n` pass across all Allowed files (V2, V4) — exit 0, ruff/mypy/bash-n clean, check_document 0 findings
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/asdl-task-01.xml` (V5) — exit 0, 34 passed, fresh JUnit XML verified

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [account_safety_doc_linter_and_shared_contracts.md](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)
- Rollback: Revert `skills/audit-account-block/resources/scripts/audit_account_block.py`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`, `skills/dev-brainstorming/scripts/start-server.sh`, and `skills/dev-brainstorming/visual-companion.md`; delete `tests/test_asdl_account_block_and_companion_integration.py`.

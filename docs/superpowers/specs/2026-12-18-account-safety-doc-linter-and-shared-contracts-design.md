# Account-Block Safety, Visual Companion Daemon Stability, Document Linter Hardening, Quota Hot-Reload, Shared Contracts, and Polyglot Impact Analysis

- **Status**: Draft (Awaiting Gate 1 Review)
- **Date**: 2026-12-18
- **PIC**: trananh
- **Change kind**: feature
- **Target Epic**: `account_safety_doc_linter_and_shared_contracts`
- **Design model**: `gemini-4-carbon-high` (Role 2.1 AI Architect & Reviewer)
- **Tracked Observations**: `#0037`, `#0040`, `#0047`, `#0051`, `#2032`, `#2034`, `#2061`, `#2062`, `#2075`, `#2175`, `#2211`, `#2224`, `#2316`, `#2322`, `#2323`, `#2358`, `#2364`, `#2397`, `#2425`, `#2437` (`20` open observations across `C-B3-14` and `C-B3-12`)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Problem Statement and Goals](#problem-statement-and-goals)
- [Approach Options and Trade-Offs](#approach-options-and-trade-offs)
- [Structural Inventory](#structural-inventory)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Component Design](#component-design)
- [Concurrency, Locking, and Pinned Existing-Test Audit](#concurrency-locking-and-pinned-existing-test-audit)
- [Proposed Wave and Work-Unit Breakdown](#proposed-wave-and-work-unit-breakdown)
- [Verification Strategy](#verification-strategy)
- [Risks and Dependencies](#risks-and-dependencies)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| `collect_profile_local_conversations` misses native `.pb` conversation files and `--fix` deletes their summaries (`#2061`) | `skills/audit-account-block/resources/scripts/audit_account_block.py:304-316` checks only `if f.endswith(".db"): local_convs.add(f[:-3])`. Native `<uuid>.pb` conversations under `.gemini/antigravity/conversations/` are excluded from `local_convs`, so `audit_profile` (`L408-418`) flags `stale_trajectories` and `stale_proto_summaries`, and `remediate_single_profile` (`L740-770`) deletes valid rows from `conversation_summaries.db` and removes `agyhub_summaries_proto.pb`. | Update `collect_profile_local_conversations` to accept `f.endswith((".db", ".pb"))` across all `NATIVE_CONV_REL_DIRS`, preserving native `.pb` trajectory summaries during both `--audit` and `--fix`. |
| `signedOut` OAuth sentinel triggers false-positive `HIGH` identity bleed on authenticated isolated profiles, and locked keychains risk `SecurityAgent` GUI modals (`#2062`) | `skills/audit-account-block/resources/scripts/audit_account_block.py:241-255` (`_has_signed_out_or_bleed_token`) returns `True` whenever `"signedOut"` appears in raw or base64-decoded `antigravityUnifiedStateSync.oauthToken`, and `audit_profile` (`L461-464`) unconditionally sets `has_identity_bleed = True` without checking whether `agy.onboarding.lastLoginUsername` (`L454-460`) and Keychain/jetski `id_token_email` (`L470-482`) agree on a non-host identity or carry `authStateWithContextSentinelKey` / `antigravity.authSync`, while missing cross-profile mismatches (`alice@gmail.com` vs `bob@gmail.com`). In addition, `audit_profile` (`L474-475`) and `skills/refresh-session/resources/scripts/refresh_session.py:36,1303,1695` pass `security unlock-keychain -p KC_PASS <kc>` before `find-generic-password`, whereas `remediate_single_profile` (`audit_account_block.py:841-844`) invokes `find-generic-password ... -g <kc>` without verifying unlock status (which triggers lingering `SecurityAgent` GUI modals if `<kc>` is locked). | Replace `_has_signed_out_or_bleed_token` with `_classify_oauth_token_row` + non-interactive `_resolve_profile_primary_email` (probe `security show-keychain-info`, unlock strictly with `-p <kc_pass>`, and abort returning `None` without calling `find-generic-password` if still locked). Flag `identity_bleed = True` on host email bleed, Keychain-vs-DB non-host mismatch, or unverified `signedOut` without isolated primary auth; exempt benign `authStateWithContextSentinelKey` (`"state":"signedOut"`) when verified isolated auth holds, and skip deleting benign sentinel rows in `--fix`. |
| `terminate_profile_processes` and remediation docs rely on broad `pgrep -f` / `pkill -9 -f` instead of a narrow Antigravity binary allowlist (`#0051`) | `skills/audit-account-block/resources/scripts/audit_account_block.py:125-160` matches `pgrep -f "antigravity_homes/<profile>"` (an unanchored prefix match where `prof1` can also prefix-match `prof10`) and applies only the hypervisor/Docker denylist `scripts/_process_safety.py:85-92` (`is_protected_pid`), still `SIGKILL`-ing non-Antigravity user processes (browsers, SSH agents, third-party LSPs like `yaml-language-server` or `dart language-server`, Python/shell jobs) or failing open if `_process_safety.py` is absent. `skills/audit-account-block/references/profile-isolation-and-remediation.md:59,162` still prescribes raw `pkill -9 -f "antigravity_homes/<profile>"`. | Enforce a narrow Antigravity binary/runtime allowlist (`is_antigravity_profile_process`: `language_server_macos`, `language_server_linux`, or `language_server` scoped under `/antigravity` / `/.gemini/` paths — never bare `"language_server"`) with exact profile-boundary matching, failing closed when `ps` command lookup is empty or lacks Antigravity runtime markers while keeping `is_protected_pid` as defense-in-depth; update `profile-isolation-and-remediation.md` lines 55-60 and 161-165. (Do not touch `scripts/_process_safety.py`, owned by sibling Sub-Epic C1b.) |
| `audit_account_block.py` renders contradictory `0 foreign trajectories` when only `stale_proto_summaries` is true (`#0040`) | `is_proto_summaries_stale` (`skills/audit-account-block/resources/scripts/audit_account_block.py:319-360`) already inspects UUID ownership inside `agyhub_summaries_proto.pb`, but `L531` folds `has_stale_proto` into `has_stale_trajectories = (stale_conv_count > 0) or has_stale_proto` and `print_audit_report` (`L1063-1066`) gates `f"{data['stale_conversation_count']} foreign trajectories"` on `stale_trajectories`, printing `0 foreign trajectories; Stale proto cache (agyhub_summaries_proto.pb)` whenever `stale_conv_count == 0` and `has_stale_proto` is true. | Gate the `"<N> foreign trajectories"` finding line in `print_audit_report` strictly on `data["stale_conversation_count"] > 0`, while preserving `stale_proto_summaries` detection (including non-UUID corrupt `.pb` payloads pinned by `test_audit_account_block.py:192-215`) and fixing native `.pb` false positives via `#2061`. |
| Visual Companion `start-server.sh` dies after command exit or at the 60s `BRAINSTORM_OWNER_PID` watchdog on Antigravity (`#2316`, `#2425`) | `skills/dev-brainstorming/scripts/start-server.sh:62-75` auto-selects `FOREGROUND="true"` for `CODEX_CI` and Windows/Git Bash (`msys*\|cygwin*\|mingw*`), but not for Antigravity agent tool shells (`ANTIGRAVITY_AGENT` verified live in `os.environ`). Furthermore, `L108-117` unconditionally computes `OWNER_PID="$(ps -o ppid= -p "$PPID")"` and passes `BRAINSTORM_OWNER_PID="$OWNER_PID"` even under `--foreground` (and overwrites caller-supplied `BRAINSTORM_OWNER_PID=""`), causing `skills/dev-brainstorming/scripts/server.cjs:314-323` to shut down after 60s when the wrapper parent exits. `skills/dev-brainstorming/visual-companion.md:50-58` lacks explicit Antigravity `IsDaemon: true` + `--foreground` instructions. | Update `start-server.sh` to: (1) auto-enable `FOREGROUND="true"` when `ANTIGRAVITY_AGENT` is non-empty (unless `--background` is explicitly passed); (2) honor caller-supplied `BRAINSTORM_OWNER_PID` (including empty `""`) via `${BRAINSTORM_OWNER_PID+x}`; and (3) leave `BRAINSTORM_OWNER_PID=""` in `--foreground` mode unless explicitly supplied by the caller. Document the Antigravity `run_command(..., IsDaemon=true)` + `--foreground` workflow in `visual-companion.md`. |
| `check_document.py` misses `stateDiagram-v2` transition lexer errors, rejects `file:///` links, counts fenced `##` headings in ToC, lacks git-tracked link checks, and over-matches `### Task <word>` (`#0047`, `#2032`, `#2175`, `#2364`, `#2397`) | In `skills/doc_quality_check/resources/scripts/check_document.py`: `L123-141` validates `flowchart` and `stateDiagram` headers only (ignoring `;`, `--`, `->` after `:` on `-->` lines inside `stateDiagram-v2`); `L157-165` joins `file:///...` onto `path.parent`; `strip_code` (`L46-60`), `headings` (`L154`), `require_toc` (`L168-170`), and `heading_structure` (`L265-270`) either ignore code fences or mishandle `~~~` / 4-backtick outer fences (whereas `spec_sections` at `L185-210` already uses CommonMark fence matching); `L163-165` has no `--check-tracked-links` check against git; and `L169` matches `^###\s+Task\s+` on prose headings like `### Task Contract Additions`. | Unify CommonMark fence tracking (`_iter_fence_states`) across `strip_code`, fence-balance validation, `headings`, `require_toc`, and `heading_structure`; narrow plan-task ToC matching to `^###\s+Task\s+\d+\b`; add `stateDiagram-v2` transition label lexer lint (`;`, `--`, `->`, skipping `state "..." as <id>` declarations); resolve local `file://` URIs via `urllib.parse.urlparse` + `unquote` (stripping `#L...` fragments); and add opt-in `--check-tracked-links` backed by an `O(1)` per-repo cached `git ls-files -z` index set over `.resolve()`-canonicalized paths. Do not touch `check_epic_readiness.py` (reserved for Wave C2a). |
| `scripts/agy_quota.py` caches sibling Python modules without `(st_mtime_ns, st_size)` invalidation (`#2034`) | `skills/check-tasks/resources/scripts/check_tasks.py:93-134` (`_load_kit_module`) reloads sibling modules when `(resolved_str, st.st_mtime_ns, st.st_size)` changes, whereas `scripts/agy_quota.py` permanently caches `_REFRESH_SESSION_MOD` (`L67-88`), `sys.modules["agy_profile_pool"]` (`L4491-4505`), and `sys.modules["_process_safety"]` (`L6247-6260`), and `SERVER_STARTUP_MTIME` (`L43, 5587, 6338`) watches only `agy_quota.py`'s own 1-second `st_mtime`. | Introduce thread-safe `_load_sibling_module(mod_name, candidates)` in `scripts/agy_quota.py` keyed by `(resolved_str, st.st_mtime_ns, st.st_size)` across those three stateless/disk-backed sibling helpers, and compute `compute_server_code_mtime() -> int` over `agy_quota.py` plus its sibling module/schema dependencies while preserving integer `SERVER_STARTUP_MTIME` / `server_code_mtime` compatibility. |
| `sync_contracts.py` allows acknowledging uncommitted Hub contracts, conflates `PENDING_RFCS` with `DRIFT_DETECTED`, walks `.venv`/`data` via unbounded `os.walk` (`> 120s`), and ignores watermark-pinning tests on `ack` (`#2211`, `#2224`, `#2358`, `#2075`) | In `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`: `cmd_ack` (`L1580-1673`) hashes dirty working-tree Hub files alongside `get_git_commit_sha(contract_dir)` without dereferencing Satellite `shared-contracts` symlinks to the Hub git toplevel or verifying commit reproducibility in `check`/`diff-check`; `evaluate_domain_sync` (`L1240-1253`) folds `bool(pending_rfcs)` into `has_drift`, causing `cmd_check` (`L1433,1441`) and `cmd_brief` (`L1516`) to report `DRIFT_DETECTED` when all files match the watermark; `scan_target_codebase` (`L930-998`, called solely by `cmd_brief` at `L1541`) returns binary set-membership `dict[str, str]` (`FOUND_IN_CODE` / `MISSING_IN_CODE`) via unbounded `os.walk`; and `cmd_ack` performs no scan for tests pinning `contract_sync.json` / 40-hex Hub SHAs. (Note: `#2358`'s file title names a shell `pgrep -f` wait-loop trap, while item (2) of `#2358`'s body documents the `> 120s` `sync_contracts.py brief` timeout.) | Dereference `contract_dir.resolve()` to `hub_toplevel` and fail-closed on uncommitted Hub canonical files in `cmd_ack` (unless `--allow-uncommitted-hub`, recording `hub_commit_sha="uncommitted"`) plus `git show <sha>:<hub_rel_path>` reproducibility warnings in `cmd_check`/`cmd_diff_check`; split `PENDING_RFCS` from `DRIFT_DETECTED`; accelerate `scan_target_codebase` via `git ls-files -z --cached --others --exclude-standard` + `2 MiB` cap + lossless set-membership early exit; and detect watermark-pinning tests on `ack` (filtering synthetic 40-hex fixtures and gating `--fail-on-pinned-tests` strictly on high-confidence live-repo pins). |
| Verify whether commit `5766aff2` on `main` already 100% resolved `#2437` (`#2437`) | Verified 100% resolved in `sync_contracts.py` on `main` by commit `5766aff2` (`2026-12-17`): `_merge_field_types` (`sync_contracts.py:228-234`) prevents `"unknown"` (`null`) from overwriting concrete types in `extract_json_fields` (`L257-266`) and `parse_api_contract` (`L381`); `cmd_check` (`L1396-1410`) exempts both `concrete -> unknown` and `unknown -> concrete` transitions under `--ignore-unacked-out-of-scope`; and `tests/test_phase3_watchdog_se12_and_c7.py:1214-1295` covers `string + null`, `string -> unknown`, and `string -> integer` breaks. Only `skill-observations/observation-log/2437-*.md` remains `status: open`. | Require zero additional production edits for `#2437` in `sync_contracts.py`; add an explicit `unknown -> concrete` regression test case in Section `"56"` `tests/test_asdl_sync_contracts_integration.py` for symmetry and close `#2437` (citing `5766aff2`) alongside the `19` newly resolved observations at Stage 4 post-merge via `./bin/d3nexus obs-close`. |
| Existing test suite paths in brief (`tests/test_sync_contracts.py`, `tests/test_check_code_impact.py`) and polyglot/contract gaps in `check_code_impact.py` (`#0037`, `#2322`, `#2323`) | The existing unit suites reside at `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`1655` lines) and `skills/impact-analysis/resources/scripts/test_check_code_impact.py` (`216` lines), not under `tests/`. In `skills/impact-analysis/resources/scripts/check_code_impact.py`: `check_downstream_callers` (`L147-157`) omits `.rs`, `.astro`, `.tsx`, `.jsx`, `.mjs`, `.cjs`; `find_paired_test` (`L245-296`) requires identical `ext`, ignores Rust inline `#[cfg(test)]` and crate-level integration imports, and skips stems `< 4` chars (`L279`); `check_test_coverage` (`L374-388, 514-527`) labels absent paired tests without reports as `0.0% Coverage` (`NO_TESTS_FOUND`) rather than `NO_PAIRED_TEST_NO_REPORT`; and neither `sync_contracts.py diff-check` callers (`#2322`) nor workspace-manifest (`pubspec.yaml`, `Cargo.toml`, `package.json`, `pnpm-workspace.yaml`) parity tests (`#2323`) are flagged or discovered. | Keep existing skill-local unit suites green while registering new Section `"56"` integration suites under `tests/test_asdl_*_integration.py`. Extend `check_code_impact.py` with polyglot extensions, cross-extension & short-stem (`len >= 2`) / parent-module / inline-Rust test discovery, `NO_PAIRED_TEST_NO_REPORT` vs measured `0.0%` reporting, `contract_gate_tests` annotation for `sync_contracts.py diff-check` suites, and `manifest_parity_tests` discovery for workspace manifests. Do not touch `check_task_contract.py` (reserved for Wave C2a). |

## Shared Contract Warnings

No `shared-contracts/` directory or symlink exists in `ai-agent-tools` (verified on `main` at `3c079eeb` / `a98ca0b5`). All CLI flags (`check_document.py --check-tracked-links`, `sync_contracts.py ack --allow-uncommitted-hub` and `--fail-on-pinned-tests`), JSON fields (`files_in_sync`, `pending_rfc_count`, `strict_failure_reason`, `warnings`, `contract_gate_tests`, `manifest_parity_tests`), and `PENDING_RFCS` status reporting are backward-compatible internal kit contracts audited against all existing test suites below. Zero shared-contract warnings apply.

## Problem Statement and Goals

Wave C3a+C4c (`C-B3-14` + `C-B3-12`) consolidates `20` open field observations across six strictly isolated kit subsystems that have zero file overlap with concurrent Sub-Epic C1b (Section `"54"`) and Wave C2a/C2b (Section `"55"`):

1. **Multi-profile account-block data loss, false-positive `HIGH` alerts, and unsafe process fencing (`#2061`, `#2062`, `#0051`, `#0040`)**: `audit_account_block.py --fix` destroys valid native `.pb` conversation summaries because `collect_profile_local_conversations` scans only `.db` files; active authenticated isolated profiles report false `HIGH` `identity_bleed` because Antigravity writes a benign `authStateWithContextSentinelKey` (`"state":"signedOut"`) placeholder into `state.vscdb` while holding real session credentials in Keychain/`antigravity.authSync`; `print_audit_report` prints `0 foreign trajectories` when only `stale_proto_summaries` is set; and `terminate_profile_processes` / `profile-isolation-and-remediation.md` still rely on broad path-substring matching rather than an Antigravity binary allowlist.
2. **Visual Companion daemon reaping in ephemeral agent shells (`#2316`, `#2425`)**: On Antigravity, `run_command` executes inside an ephemeral wrapper shell (`ANTIGRAVITY_AGENT`), reaping `nohup` background processes upon turn exit and feeding a short-lived `BRAINSTORM_OWNER_PID` to `server.cjs`'s 60-second `lifecycleCheck` even when `--foreground` is passed.
3. **Mechanical Markdown & Mermaid linter blind spots and false positives (`#0047`, `#2032`, `#2175`, `#2364`, `#2397`)**: `check_document.py` misses `stateDiagram-v2` transition lexer errors (`;`, `--`, `->`), treats `file:///absolute/path#L10-L20` URIs as broken relative paths, counts `##` headings inside ```` ```markdown ```` / `~~~` code fences as missing ToC sections, demands ToC links for prose `### Task Contract Additions` subsections, and passes specs linking to untracked local files that later fail in clean review/implementation worktrees.
4. **Stale in-memory sibling modules in the `check-quota` daemon (`#2034`)**: Long-lived `scripts/agy_quota.py` HTTP server processes cache `refresh_session.py`, `agy_profile_pool.py`, and `_process_safety.py` in memory without `(st_mtime_ns, st_size)` invalidation and exclude sibling modules from `SERVER_STARTUP_MTIME`.
5. **Shared-contract watermark fragility and `> 120s` codebase scans (`#2211`, `#2224`, `#2358`, `#2075`, `#2437`)**: `sync_contracts.py ack` accepts uncommitted Hub contract edits alongside a Hub `HEAD` SHA that does not contain them; `cmd_check` conflates unacknowledged historical RFCs (`PENDING_RFCS`) with file/schema drift (`DRIFT_DETECTED`); `scan_target_codebase` walks untracked `.venv` and `data` trees via `os.walk`, exceeding `120s` timeouts; `cmd_ack` does not warn when existing tests hardcode old Hub SHAs or `contract_sync.json` watermarks; and `#2437` (already fixed in code by `5766aff2`) remains open in the observation log.
6. **Polyglot blind spots and misclassified downstream callers in `check_code_impact.py` (`#0037`, `#2322`, `#2323`)**: `check_code_impact.py` skips `.rs`, `.astro`, `.tsx`, and `.jsx` files in caller scans, misses cross-extension and short-stem (`< 4` chars) or crate-level nested tests, reports unmeasured files without paired tests as `0.0% Coverage` rather than `NO_PAIRED_TEST_NO_REPORT`, fails to warn that `sync_contracts.py diff-check` callers belong only on the final contract-ack task, and misses YAML/TOML/JSON workspace-manifest parity tests when `pubspec.yaml`, `Cargo.toml`, or `package.json` changes.

### Goals

- Eliminate `.pb` trajectory deletion, `signedOut` sentinel false positives, `0 foreign trajectories` contradictions, and non-Antigravity `SIGKILL` hazards in `audit_account_block.py` and `profile-isolation-and-remediation.md`.
- Keep Visual Companion alive reliably on Antigravity and other ephemeral-shell runtimes via `ANTIGRAVITY_AGENT` auto-foregrounding, clean `BRAINSTORM_OWNER_PID` handling, and explicit `IsDaemon: true` launch guidance in `visual-companion.md`.
- Harden `check_document.py` with CommonMark fence-aware section/anchor scanning, `^###\s+Task\s+\d+\b` plan-task matching, `file:///` URI resolution, `--check-tracked-links`, and `stateDiagram-v2` transition lexer linting — with zero edits to `check_epic_readiness.py`.
- Add thread-safe `(resolved_path, st_mtime_ns, st_size)` sibling-module hot-reload and composite daemon code fingerprinting to `scripts/agy_quota.py`.
- Enforce committed-Hub watermarks (`--allow-uncommitted-hub` override + `check`/`diff-check` reproducibility warnings), distinct `PENDING_RFCS` status, sub-second `git ls-files -z` bounded scanning, watermark-pinning test detection on `ack`, and formal closure of `#2437` (`5766aff2`) in `sync_contracts.py`.
- Upgrade `check_code_impact.py` for polyglot `.rs`/`.astro`/`.tsx`/`.jsx` & short-stem nested test discovery, `NO_PAIRED_TEST_NO_REPORT` vs measured `0.0%` distinction, `contract_gate_tests` (`sync_contracts.py diff-check`) tagging, and `manifest_parity_tests` discovery — with zero edits to `check_task_contract.py`.

## Approach Options and Trade-Offs

**Concrete defect scenario**: A satellite repository adds a new workspace package in `pubspec.yaml`, updates mapped DTO files, and runs `sync_contracts.py brief` + `ack` during an epic while a long-running `agy_quota.py` daemon and 27 isolated Antigravity profiles (plus Docker Desktop mounting `Docker.raw` inside an `antigravity_homes/<profile>` path) run on the same macOS host. Mid-epic, an uncommitted edit sits in the Hub's `shared-contracts/` checkout, an intermediate task runs a downstream regression suite containing `sync_contracts.py diff-check`, and a satellite test pins the previous 40-hex `hub_commit_sha`.

- **Option A (Recommended — Fast In-Process Static Guards, Git-Index Bounded Scans, and Strict Allowlists)**:
  - In the defect scenario: `audit_account_block.py --fix` skips Docker's VM via an explicit Antigravity binary allowlist, preserves `.pb` conversations, and keeps authenticated `authStateWithContextSentinelKey` profiles `CLEAN`; `sync_contracts.py brief` finishes in `< 1s` via `git ls-files -z --cached --others --exclude-standard` + `2 MiB` file cap; `sync_contracts.py ack` refuses the dirty Hub state up front (exit `1`) and statically detects/warns on the SHA-pinning test in `< 100 ms` without spawning heavyweight test runners; `check_code_impact.py` flags the `diff-check` test as `contract_gate_tests` and discovers the `pubspec.yaml` parity test; and `agy_quota.py` hot-reloads modified sibling modules on `(st_mtime_ns, st_size)` change.
- **Option B (Subprocess Test Execution Inside `sync_contracts.py ack` & Unconditional `--check-tracked-links`)**:
  - In the defect scenario: `sync_contracts.py ack` spawns `pytest` / `flutter test` / `cargo test` directly whenever a SHA-pinning test is found, and `check_document.py` rejects untracked link targets unconditionally even in scratch/non-git temp directories. This breaks Stage 2 Role 2.1 runs (where executing test suites is prohibited and polyglot toolchains risk OOM lock contention) and breaks existing `tempfile.TemporaryDirectory()` document linter unit tests.
- **Option C (Filesystem `os.walk` Blacklist Tuning Only & Denylist-Only Process Fencing)**:
  - In the defect scenario: expanding `EXCLUDED_DIRS` in `os.walk` without `git ls-files -z` still traverses arbitrary user-named dataset/cache folders (`ml_runs/`, `raw_audio_cache/`) ignored by `.gitignore`, risking `> 120s` timeouts; and extending process denylists instead of requiring an Antigravity binary allowlist leaves unknown host daemons exposed to `SIGKILL`.

| Dimension | Option A (Recommended) | Option B (Subprocess in `ack` + Always-On Tracked Links) | Option C (`os.walk` Blacklist + Process Denylist Only) |
|---|---|---|---|
| Host process & data safety (`#0051`, `#2061`, `#2062`) | Fail-closed Antigravity binary allowlist + `.pb` & OAuth sentinel parity | Same allowlist | Vulnerable to unlisted host daemons under `antigravity_homes/<profile>` |
| `sync_contracts.py brief` & `ack` latency (`#2358`, `#2075`) | `< 1.5s` via `git ls-files -z` + `< 150ms` static pin scan (opt-in `--fail-on-pinned-tests`) | Multi-minute toolchain test runs inside `ack`; violates Role 2.1 no-test boundary | `> 120s` on custom `.gitignore`d dataset folders |
| Backward compatibility with pinned unit suites | 100% green (`--check-tracked-links` opt-in; non-git temp dirs fall back cleanly) | Breaks non-git `TemporaryDirectory` link checks | Green but misses root causes |
| Sibling-session isolation | Touch only the 6 scoped subsystems + Section `"56"` of `scripts/verify.sh` | Same | Same |

**Recommendation**: Adopt **Option A**.

## Structural Inventory

- **No new daemons, background services, queues, or external third-party packages** (100% Python standard library + POSIX bash).
- **Modified isolated kit modules (`6` subsystems)**:
  1. `skills/audit-account-block/resources/scripts/audit_account_block.py` and `skills/audit-account-block/references/profile-isolation-and-remediation.md`
  2. `skills/dev-brainstorming/scripts/start-server.sh` and `skills/dev-brainstorming/visual-companion.md`
  3. `skills/doc_quality_check/resources/scripts/check_document.py`
  4. `scripts/agy_quota.py`
  5. `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
  6. `skills/impact-analysis/resources/scripts/check_code_impact.py`
- **Existing unit test suites (preserved / extended only where pinned fixtures require)**:
  - `skills/audit-account-block/resources/scripts/test_audit_account_block.py`
  - `skills/doc_quality_check/resources/scripts/test_check_document.py`
  - `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (1-line committed-Hub alignment at `L1026-1027` in `test_cdg_ec_05` for `#2211`)
  - `skills/impact-analysis/resources/scripts/test_check_code_impact.py`
- **New Section `"56"` integration test suites (`scripts/verify.sh` + `tests/`)**:
  - `tests/test_asdl_account_block_and_companion_integration.py` (`#2061`, `#2062`, `#0051`, `#0040`, `#2316`, `#2425`)
  - `tests/test_asdl_check_document_and_quota_reload_integration.py` (`#0047`, `#2032`, `#2175`, `#2364`, `#2397`, `#2034`)
  - `tests/test_asdl_sync_contracts_integration.py` (`#2211`, `#2224`, `#2358`, `#2075`, `#2437`)
  - `tests/test_asdl_check_code_impact_integration.py` (`#0037`, `#2322`, `#2323`)
  - `tests/test_asdl_e2e_acceptance_integration.py` (Tier C end-to-end acceptance across all `20` observation contracts; observation frontmatter closure deferred to Stage 4 post-merge `./bin/d3nexus obs-close`)

## Architecture and Data Flow

```mermaid
flowchart TD
    subgraph S1["1. Account Safety & Visual Companion (C-B3-14)"]
        AAB["audit_account_block.py<br/>(.db/.pb scan, OAuth sentinel parity,<br/>binary allowlist, >0 foreign label)"]
        VC["start-server.sh + visual-companion.md<br/>(ANTIGRAVITY_AGENT auto-foreground,<br/>empty BRAINSTORM_OWNER_PID in foreground)"]
    end

    subgraph S2["2. Document Linter & Quota Hot-Reload (C-B3-14)"]
        CDOC["check_document.py<br/>(CommonMark fence-aware ToC, Task N regex,<br/>file:/// URI, --check-tracked-links,<br/>stateDiagram-v2 transition lexer lint)"]
        AQ["scripts/agy_quota.py<br/>(_load_sibling_module (path, mtime_ns, size)<br/>+ composite compute_server_code_mtime)"]
    end

    subgraph S3["3. Shared Contracts & Impact Analysis (C-B3-12)"]
        SC["sync_contracts.py<br/>(cmd_ack uncommitted-Hub gate & pin scan,<br/>PENDING_RFCS vs DRIFT_DETECTED,<br/>git ls-files -z bounded 2 MiB scan)"]
        CCI["check_code_impact.py<br/>(.rs/.astro/.tsx/.jsx + short-stem tests,<br/>NO_PAIRED_TEST_NO_REPORT vs 0.0%,<br/>contract_gate_tests & manifest_parity_tests)"]
    end

    AAB --> V56["scripts/verify.sh Section 56<br/>(5 test_asdl_*_integration.py suites)"]
    VC --> V56
    CDOC --> V56
    AQ --> V56
    SC --> V56
    CCI --> V56
```

## Component Design

### 1. Account-Block Safety & Isolation Remediation (`audit_account_block.py`, `profile-isolation-and-remediation.md`)

1. **Native `.pb` Trajectory Ownership (`#2061`)**:
   - In `collect_profile_local_conversations(p_dir: str) -> set[str]` (`audit_account_block.py:304-317`), accept `f.endswith((".db", ".pb"))` and strip the 3-character extension (`f[:-3]`) across all six `NATIVE_CONV_REL_DIRS`.
   - Native `<uuid>.pb` conversations are included in `local_convs`, preventing false `stale_trajectories` / `stale_proto_summaries` alerts in `audit_profile` and preventing `remediate_single_profile` (`--fix`) from deleting valid summary rows or `agyhub_summaries_proto.pb`.

2. **Report Rendering Gate for Foreign Trajectories (`#0040`)**:
   - In `print_audit_report(report: dict)` (`audit_account_block.py:1063-1066`), change `if data["vulnerabilities"]["stale_trajectories"]:` to `if data["stale_conversation_count"] > 0:` before appending `f"{data['stale_conversation_count']} foreign trajectories"`.
   - When `stale_conversation_count == 0` and `stale_proto_summaries` is `True`, the report prints only `"Stale proto cache (agyhub_summaries_proto.pb)"` (never `"0 foreign trajectories"`). Keep `is_proto_summaries_stale` (`L319-360`) flagging corrupt non-UUID `.pb` payloads while accepting empty `0`-byte files and `.pb` caches whose UUIDs belong to `local_convs` (now including `.pb` conversations from `#2061`).

3. **OAuth `signedOut` Sentinel Disambiguation, Headless Keychain Safety & Keychain-to-DB Parity (`#2062`)**:
   - Add `_resolve_profile_primary_email(p_dir: str, profile_name: str) -> str | None` with a strict zero-GUI-popup contract:
     - First reads `.gemini/jetski-standalone-oauth-token` (`id_token_email`) if present and non-empty (zero `security` CLI invocation needed).
     - Otherwise, for `profile_name not in ("danhdue", "default")` when `kc_path = Library/Keychains/<profile_name>.keychain-db` is a physical file on disk:
       1. Probes lock status non-interactively via `security show-keychain-info <kc_path>` (`stdin=subprocess.DEVNULL, capture_output=True, timeout=2`, which exits `0` when unlocked and non-zero when locked without triggering `SecurityAgent`).
       2. Only if locked (`returncode != 0`), attempts non-interactive unlock **strictly with explicit `-p <kc_pass>`** (`kc_pass = os.environ.get("AGY_KEYCHAIN_PASS", KC_PASS)` matching `audit_account_block.py:474` and `refresh_session.py:36,1303,1695` — **never** calling `security unlock-keychain` without `-p`). If `not kc_pass` or `unlock-keychain -p` returns non-zero (custom/mismatched keychain password or inaccessible keychain), immediately returns `None` **without** invoking `find-generic-password` on the locked keychain (preventing macOS `securityd` from spawning interactive `SecurityAgent` GUI password modals that linger on screen past subprocess `timeout=2`; this also replaces the unguarded `find-generic-password ... -g` call in `remediate_single_profile` at `L841-844`).
       3. Only after step 1 or step 2 confirms the keychain is unlocked (`returncode == 0`), runs `security find-generic-password -s gemini -a antigravity -w <kc_path>` (falling back to `security find-generic-password -s gemini -w <kc_path>`, `stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2`) and decodes `go-keyring-base64:` JSON `id_token_email`, returning `None` quietly on any non-zero exit or decode error.
   - Add `_classify_oauth_token_row(raw_val: str, profile_name: str) -> dict[str, bool]` inspecting both `raw_val` and its base64-decoded UTF-8 text (`decoded`):
     - `host_email_bleed`: `profile_name != "danhdue"` and `"danhdue@gmail.com"` in `raw_val` or `decoded`.
     - `has_signed_out`: `"signedOut"` in `raw_val` or `decoded`.
     - `is_context_sentinel`: `"authStateWithContextSentinelKey"` in `raw_val` or `decoded`.
   - In `audit_profile` (`L448-483`), inspect `ItemTable` in `state.vscdb` for:
     - `last_user`: `agy.onboarding.lastLoginUsername` inside `google.google-antigravity` JSON (stripped);
     - `has_auth_sync`: any non-empty row whose `key` contains `"antigravity.authSync"` (including `secret://{"extensionId":"google.google-antigravity","key":"antigravity.authSync"}`);
     - `oauth_info`: `_classify_oauth_token_row(oauth_raw, profile_name)`.
   - Compute `has_verified_isolated_identity`:
     - `bool(last_user)` and `last_user.lower() != "danhdue@gmail.com"` and (
       `(primary_email is not None and primary_email.lower() == last_user.lower())`
       or `(primary_email is None and (has_auth_sync or oauth_info["is_context_sentinel"]))`
     ).
   - Set `has_identity_bleed = True` if and only if ANY of the following holds:
     1. `last_user.lower() == "danhdue@gmail.com"` or `(primary_email is not None and primary_email.lower() == "danhdue@gmail.com")`;
     2. `oauth_info["host_email_bleed"]` is `True`;
     3. `bool(last_user)` and `primary_email is not None` and `last_user.lower() != primary_email.lower()` (cross-profile Keychain vs `state.vscdb` mismatch);
     4. `oauth_info["has_signed_out"]` is `True` and `not has_verified_isolated_identity` (unauthenticated `signedOut` fallback risk, preserving `test_audit_detects_base64_signed_out_oauth_token` where `last_user` is absent).
   - In `remediate_single_profile` (`L815-862`): reuse `_resolve_profile_primary_email` (eliminating the unguarded `L841-844` Keychain call), delete `antigravityUnifiedStateSync.oauthToken` only when `oauth_info["host_email_bleed"]` or (`oauth_info["has_signed_out"]` and not `has_verified_isolated_identity`), and repair `agy.onboarding.lastLoginUsername` whenever it equals `"danhdue@gmail.com"` OR when `primary_email` is a non-host email differing from `last_user`. Update Rule 2.2 in `profile-isolation-and-remediation.md` accordingly.

4. **Antigravity Binary Allowlist Process Fencing (`#0051`)**:
   - Define `ANTIGRAVITY_BINARY_ALLOWLIST: tuple[str, ...] = ("antigravity ide.app", "antigravity.app", "/.gemini/antigravity", "/.gemini/bin/agy", "/.antigravity/", "/.antigravity-ide/", "/.antigravity-cli/", "language_server_macos", "language_server_linux", "jetski")` (omitting bare `"language_server"` so third-party editor LSP binaries such as `yaml-language-server`, `dart language-server`, `typescript-language-server`, or `rust-analyzer` are never substring-matched), `_ANTIGRAVITY_SCOPED_LSP_OR_CLI_RE = re.compile(r"(?:/antigravity[^/\s]*/|/\.gemini/)[^\s]*\b(?:language_server(?:_[a-z0-9_]+)?|agy)\b", re.IGNORECASE)`, and `_FALLBACK_PROTECTED_SUBSTRINGS: tuple[str, ...] = ("com.docker.", "docker.app", "docker desktop", "docker.raw", "com.apple.virtualization", "virtualization.framework", "qemu-system", "colima", "orbstack", "containerd", "vpnkit", "lima")`.
   - Add `is_antigravity_profile_process(command_line: str, profile_name: str) -> bool`:
     - Returns `False` on empty `command_line` (fail-closed when `ps` lookup fails or PID exited).
     - Requires an exact profile boundary match: `re.search(rf"antigravity_homes/{re.escape(profile_name)}(?:/|\s|$|[\"'])|\bAGY_PROFILE={re.escape(profile_name)}(?:\s|$|[\"'])", command_line)` so profile `tran` never matches `trananh`.
     - Rejects (`False`) any command matching `_FALLBACK_PROTECTED_SUBSTRINGS` or `_process_safety.is_protected_host_or_vm_process(command_line)`.
     - Requires (`True` only if) `command_line.lower()` contains at least one marker in `ANTIGRAVITY_BINARY_ALLOWLIST` or matches `_ANTIGRAVITY_SCOPED_LSP_OR_CLI_RE`.
   - In `terminate_profile_processes(profile_name: str)` (`audit_account_block.py:125-160`), resolve each candidate PID's full command line via `ps -p <pid> -o command=` (using `_process_safety.read_pid_command` when available, with direct `subprocess.run(["ps", "-p", str(pid), "-o", "command="], ...)` fallback) and send `SIGKILL` ONLY when `pid not in protected`, `not is_protected_pid`, AND `is_antigravity_profile_process(cmd, profile_name)` is `True`.
   - Update `skills/audit-account-block/references/profile-isolation-and-remediation.md` (Rule 2.1 `L54-61` and Section 3 `L160-165`) to replace raw `pkill -9 -f "antigravity_homes/<profile>"` with allowlist-filtered process fencing (`audit_account_block.py --fix --target <profile>` and `ps`/`awk` allowlist snippet excluding `com.docker.`, hypervisors, and third-party LSPs).

### 2. Visual Companion Ephemeral-Shell & `BRAINSTORM_OWNER_PID` Lifecycle (`start-server.sh`, `visual-companion.md`)

1. **Antigravity Ephemeral-Shell Auto-Foreground & `BRAINSTORM_OWNER_PID` Guard (`#2316`, `#2425`)**:
   - In `skills/dev-brainstorming/scripts/start-server.sh`:
     - Alongside `CODEX_CI` and `MSYSTEM`/`msys*|cygwin*|mingw*` (`L62-75`), auto-set `FOREGROUND="true"` when `[[ -n "${ANTIGRAVITY_AGENT:-}" && "$FOREGROUND" != "true" && "$FORCE_BACKGROUND" != "true" ]]` (`ANTIGRAVITY_AGENT` is set in Antigravity `run_command` tool invocations, verified via live environment probe, and absent in user-opened interactive terminals).
     - Replace unconditional `OWNER_PID` assignment (`L105-118`) with:
       - If `BRAINSTORM_OWNER_PID` was explicitly set in the caller's environment (`[[ "${BRAINSTORM_OWNER_PID+x}" == "x" ]]`), preserve `OWNER_PID="$BRAINSTORM_OWNER_PID"` verbatim (allowing `BRAINSTORM_OWNER_PID=""` to disable `ownerPid` monitoring in any mode).
       - Else if `[[ "$FOREGROUND" == "true" ]]`, set `OWNER_PID=""` so `server.cjs` (`L82`: `process.env.BRAINSTORM_OWNER_PID ? Number(...) : null`) disables the 60-second `ownerAlive()` kill check and relies on the persistent daemon supervisor (`IsDaemon: true` / terminal foreground signals) plus `IDLE_TIMEOUT_MS`.
       - Else (background `nohup` mode in persistent shells), resolve `OWNER_PID="$(ps -o ppid= -p "$PPID" 2>/dev/null | tr -d ' ')"` as today, falling back to `""` (rather than ephemeral `$PPID` or `1`) when `OWNER_PID` is empty or `<= 1`! (Note: previously `L109-111` fell back to `OWNER_PID="$PPID"`, which guaranteed death in 60s because `$PPID` is the ephemeral subshell running `start-server.sh`!)
2. **Visual Companion Documentation (`skills/dev-brainstorming/visual-companion.md`)**:
   - In `## Starting a Session` (`L50-68`), add an explicit **Antigravity & Ephemeral-Shell Harnesses** subsection instructing agents on Antigravity to launch `scripts/start-server.sh --project-dir /path/to/project --foreground` via `run_command` with `IsDaemon: true` (`WaitMsBeforeAsync: 5000`), and read `$STATE_DIR/server-info` if startup stdout was backgrounded before flush.

### 3. Document Linter Hardening (`check_document.py`)

1. **CommonMark Fence-Aware Line Scanner (`#2175`)**:
   - Add `_iter_fence_states(raw_lines: list[str]) -> tuple[list[tuple[int, str]], bool]` in `skills/doc_quality_check/resources/scripts/check_document.py` implementing the CommonMark fenced-code rule already proven in `spec_sections` (`L196-203`):
     - An opening fence matches `r"^ {0,3}(`{3,}|~{3,})(.*)$"` where a backtick fence's info string (`group(2)`) contains no backticks.
     - While inside an open `fence`, only `r"^ {0,3}(`{3,}|~{3,})\s*$"` with `group(1)[0] == fence[0]` and `len(group(1)) >= len(fence)` closes it; inner shorter fences (e.g. ```` ```markdown ```` inside ```` ````markdown ````) neither close nor toggle the outer fence.
     - Returns `(unfenced_numbered_lines, has_unclosed_fence)`.
   - Refactor `strip_code(text)` (`L46-60`), unbalanced-fence detection (`L80-82`), `headings` anchor collection (`L154`), `require_toc` section/task discovery (`L168-170`), and `heading_structure(path)` (`L265-270`) to use `_iter_fence_states`, so `##` and `###` lines inside ```` ``` ```` or `~~~` fenced blocks never trigger ToC or bilingual structure findings.

2. **Narrowed Plan-Task ToC Pattern (`#2397`)**:
   - In `check_file` under `if require_toc:` (`L169`), match plan task headings across unfenced lines with `re.match(r"^###\s+Task\s+\d+\b", ln)` instead of `r"^###\s+Task\s+"`.
   - Numbered plan tasks (`### Task 1: Build it`, `### Task 02 — Parser`) continue to require ToC links, while architectural H3 headings (`### Task Contract Additions`, `### Task Check Changes`) pass without ToC clutter.

3. **`stateDiagram-v2` Transition Label Lexer Lint (`#0047`)**:
   - In `check_file`'s fenced diagram scanner (`L85-141`), track `in_state_diagram = False` (reset on fence open/close and when `flowchart` starts; enabled when `re.match(r"^stateDiagram-v2\b", stripped)` matches).
   - While `in_state_diagram` is `True`, ignore `%%` comment lines, `note left/right of` lines, and `state` declaration/alias lines (`re.match(r'^state\s+(?:"[^"]*"|\S+)(?:\s+as\s+\w+)?\b', stripped)`, preventing quoted state descriptions containing `-->` and `:` from being misparsed as transitions); for remaining transition lines matching `r"^.+?-->.+?:\s*(.+)$"`, inspect the post-colon transition label for Mermaid `stateDiagram-v2` statement/operator tokens:
     - `;` (statement terminator),
     - `->` (arrow operator, including `-->`),
     - `--` (concurrent-region divider, checked after masking `-->` / `->` so `-->` reports arrow/double-hyphen cleanly without duplicate confusion).
   - Emit `(path, i, f"invalid token(s) {', '.join(bad_tokens)} in Mermaid stateDiagram-v2 transition label: {stripped} (avoid ';', '--', and '->' after ':')")`. Verified `0` false positives across all `978` tracked non-`.vi.md` Markdown files in `ai-agent-tools`.

4. **`file:///` Absolute URI Resolution (`#2032`)**:
   - Add `_resolve_local_link_target(doc_path: pathlib.Path, link: str) -> tuple[pathlib.Path | None, str | None]`:
     - Exempt `("http://", "https://", "mailto:", "conversation://")` and template placeholders `"<" in link` -> `(None, None)`.
     - When `link.startswith("file://")`:
       - Parse with `urllib.parse.urlparse(link)`.
       - If `parsed.netloc not in ("", "localhost")` or not `parsed.path`: return `(None, f"link does not resolve: {link}")`.
       - Decode filesystem path via `pathlib.Path(urllib.parse.unquote(parsed.path))` (stripping `#L10-L20` or heading fragments automatically via `urlparse`).
       - Return `(target, None)` if `target.exists()` else `(None, f"link does not resolve: {link}")`.
     - Otherwise resolve `target = (doc_path.parent / link.split("#", 1)[0]).resolve()` and return `(target, None)` if `target.exists()` else `(None, f"link does not resolve: {link}")`.

5. **Opt-In `--check-tracked-links` Worktree Safety Flag (`#2364`)**:
   - Add `--check-tracked-links` to `check_document.py` (`argparse` + `check_file(..., check_tracked_links: bool = False)`).
   - Standardize `_is_git_tracked_or_staged(doc_repo_root: pathlib.Path, target: pathlib.Path, *, lexical_target: pathlib.Path | None = None) -> bool` on an `O(1)` per-repository cached git index set (`_TRACKED_INDEX_CACHE: dict[pathlib.Path, frozenset[str]]`):
     - Resolves `doc_repo_root` once per `check_file` via `git -C <doc_path.parent.resolve()> rev-parse --show-toplevel` and canonicalizes `resolved_root = pathlib.Path(top).resolve()` (if `doc_path` is not inside a git worktree, skip tracked-link enforcement).
     - Populates `_TRACKED_INDEX_CACHE[resolved_root]` once via a single `git -C <resolved_root> ls-files -z` subprocess (`O(1)` git invocations per repository across all links and documents, capturing both committed and `git add`-staged index paths).
     - Canonicalizes `resolved_target = target.resolve()` (handling macOS `/var` -> `/private/var` symlinks and linked worktrees reliably) before computing `rel_posix = resolved_target.relative_to(resolved_root).as_posix()`; rejects targets outside `resolved_root` (also checking `lexical_target` relative to `resolved_root` before dereferencing when the link points directly to a git-tracked symlink).
     - Returns `True` if `rel_posix in tracked_set`, or — when `resolved_target.is_dir()` — if `any(p.startswith(f"{rel_posix}/") for p in tracked_set)`.
   - When `check_tracked_links` is `True` and a resolved local link target fails `_is_git_tracked_or_staged`, append `(path, i, f"link target is untracked and will not exist in a worktree: {link}")`.

### 4. Quota Daemon Sibling-Module Hot-Reload (`scripts/agy_quota.py`)

1. **`(resolved_path, st_mtime_ns, st_size)` Sibling Module Cache (`#2034`)**:
   - Add `_SIBLING_MOD_LOCK = threading.RLock()` and `_SIBLING_MOD_CACHE: dict[str, tuple[tuple[str, int, int], Any]] = {}` in `scripts/agy_quota.py`.
   - Implement `_load_sibling_module(mod_name: str, candidates: Sequence[Path], *, register_sys_modules: bool = True) -> Any`:
     - Finds the first `cand` where `cand.is_file()`; computes `sig = (str(cand.resolve()), st.st_mtime_ns, st.st_size)`.
     - Under `_SIBLING_MOD_LOCK`, returns cached `mod` when `_SIBLING_MOD_CACHE.get(mod_name)` matches `sig` (and `not register_sys_modules or sys.modules.get(mod_name) is mod`).
     - Otherwise loads a fresh module from `importlib.util.spec_from_file_location(mod_name, str(cand))`, executes `spec.loader.exec_module(mod)` before replacing `_SIBLING_MOD_CACHE[mod_name]` (so a transient syntax error during partial disk write never poisons the cache or leaves a half-executed module in `sys.modules`), registers `sys.modules[mod_name] = mod` when `register_sys_modules=True`, and returns `mod`.
   - Route `_load_refresh_session_module()` (`L70-89`, keeping `_REFRESH_SESSION_MOD` synchronized), `_sync_pool_quota_cache()` (`agy_profile_pool.py` at `L4494-4505`), and `_is_protected_quota_pid()` (`_process_safety.py` at `L6248-6260`) through `_load_sibling_module`.
   - **State invariant**: `_load_sibling_module` is restricted strictly to stateless or disk/flock-backed helper modules (`refresh_session`, `agy_profile_pool`, `_process_safety`) that do not hold irreplaceable in-memory singletons, background threads, or connection pools across reloads.
2. **Composite Daemon Code Fingerprint (`#2034`)**:
   - Add `_WATCHED_SIBLING_PATHS` covering `agy_quota.py`, `agy_profile_pool.py`, `_process_safety.py`, `persona_config.py`, `personas.default.json`, and `skills/refresh-session/resources/scripts/refresh_session.py`.
   - Add `compute_server_code_mtime() -> int`: hashes `(resolved_path, st.st_mtime_ns, st.st_size)` across existing watched files via `hashlib.blake2b(digest_size=6)` into a positive 48-bit integer (falling back to `int(Path(__file__).stat().st_mtime)` only if `stat` fails), initializes `SERVER_STARTUP_MTIME: int = compute_server_code_mtime()`, and compares `compute_server_code_mtime()` in both `_check_and_schedule_hot_reload` (`L5587-5590`) and `start_server_daemon` (`L6338-6340`).

### 5. Shared-Contract Sync Hardening (`sync_contracts.py`)

1. **Uncommitted Hub Guard on `ack`, Satellite Symlink Dereferencing & Commit-Reproducibility Warnings (`#2211`)**:
   - Add `--allow-uncommitted-hub` (`action="store_true"`) to `ack` subparser (`sync_contracts.py:2525-2536`).
   - Add `inspect_hub_git_state(contract_dir: Path) -> dict[str, Any]`:
     - Dereferences `resolved_dir = contract_dir.resolve()` first so Satellite `shared-contracts` symlinks (including nested `.worktrees/<epic_dir>` relative symlinks) resolve into the physical Hub `shared-contracts/<domain>` directory.
     - Checks `git -C <resolved_dir> rev-parse --is-inside-work-tree`. When outside git (e.g. non-git unit test fixtures), returns `{"in_git": False, "hub_toplevel": None, "repo_rel_files": {}, "dirty_files": [], "head_sha": None}`.
     - When inside git, resolves `hub_toplevel = Path(git -C <resolved_dir> rev-parse --show-toplevel).resolve()`, computes each canonical file's Hub-toplevel-relative POSIX path `repo_rel_path = (resolved_dir / fn).resolve().relative_to(hub_toplevel).as_posix()` (e.g. `"shared-contracts/nexus/api_contract.md"`, never bare `"api_contract.md"`), and runs `git -C <hub_toplevel> status --porcelain --untracked-files=all -- <repo_rel_paths...>` plus `git -C <hub_toplevel> rev-parse --verify HEAD` (and `get_git_commit_sha(resolved_dir)`).
   - In `cmd_ack`: when `hub_git["in_git"]` is `True` and (`hub_git["dirty_files"]` is non-empty or `hub_git["head_sha"] is None`):
     - If `not args.allow_uncommitted_hub`: print `ERROR: UNCOMMITTED_HUB_CONTRACTS: canonical Hub contract file(s) have uncommitted changes (<files>); commit Hub shared-contracts first or pass --allow-uncommitted-hub` to `sys.stderr` and return `1` without writing `.agents/contract_sync.json`.
     - If `args.allow_uncommitted_hub`: set `hub_commit = "uncommitted"` and emit a warning on `sys.stderr`.
   - Add `check_hub_commit_reproducibility(contract_dir: Path, dom_data: dict[str, Any], live_hashes: dict[str, str]) -> list[str]` invoked in `cmd_check` and `cmd_diff_check` (Satellite mode):
     - Dereferences `resolved_dir = contract_dir.resolve()`, resolves `hub_toplevel = Path(git -C <resolved_dir> rev-parse --show-toplevel).resolve()`, and computes `repo_rel_path = (resolved_dir / fn).resolve().relative_to(hub_toplevel).as_posix()` for each canonical file `fn`.
     - When `dom_data.get("file_hashes") == live_hashes`, if `recorded_sha == "uncommitted"` or (`in_git` and `git -C <hub_toplevel> show f"{recorded_sha}:{repo_rel_path}"` fails or hashes to a value differing from `dom_data["file_hashes"][fn]`), emit a warning `"WARNING: UNREPRODUCIBLE_HUB_PROOF: acknowledged hashes for '<domain>' match working tree but not recorded hub_commit_sha '<recorded_sha>'"` (printed to `sys.stderr` in text mode and surfaced in additive `"warnings": [...]` in JSON mode).

2. **Separating `PENDING_RFCS` from `DRIFT_DETECTED` (`#2224`)**:
   - In `evaluate_domain_sync` (`sync_contracts.py:1240-1262`):
     - `has_contract_drift = (snapshot_id != dom_data.get("snapshot_id") or files_changed or any(bool(v) for v in semantic_deltas.values()))`
     - `has_pending_rfcs = bool(pending_rfcs)`
     - `sync_status = "DRIFT_DETECTED" if has_contract_drift else ("PENDING_RFCS" if has_pending_rfcs else "IN_SYNC")`
     - Return `"has_drift": has_contract_drift`, `"has_pending_rfcs": has_pending_rfcs`, `"files_in_sync": not has_contract_drift`, `"pending_rfc_count": len(pending_rfcs)`, and `"sync_status": sync_status`.
   - In `cmd_check` global mode (`L1430-1470`):
     - Emit `"status": sync_status`, `"files_in_sync": not has_contract_drift`, `"pending_rfc_count": len(pending_rfcs)`, `"pending_rfcs": pending_rfcs`, and `"strict_failure_reason": ("contract_drift" if has_contract_drift else ("pending_rfcs" if has_pending_rfcs else None))` when `strict` is `True`.
     - In human text mode, print `Domain '<domain>' status: PENDING_RFCS (files match watermark; <N> pending entry/entries)` when `sync_status == "PENDING_RFCS"`, and under `--strict` print the specific failure reason (`contract_drift` vs `pending_rfcs`), returning exit `1` whenever `strict and (has_contract_drift or has_pending_rfcs)`.
   - In `cmd_brief` (`L1516`): pass `sync_status = eval_res["sync_status"]`.

3. **Fast Bounded `git ls-files -z` Codebase Scan (`#2358`)**:
   - Expand `EXCLUDED_DIRS` (`sync_contracts.py:53-65`) with `{".venv", "venv", "env", "data", "datasets", "models", "checkpoints", "logs", "coverage", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", "Pods", ".gradle", ".idea", "vendor"}` and set `MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024` (`2 MiB`).
   - Add `_iter_scannable_source_files(repo_root: Path) -> Iterator[Path]`:
     - Runs `git -C <repo_root> ls-files -z --cached --others --exclude-standard` (`timeout=10`); when `returncode == 0`, splits on `b"\0"`, filters by `SOURCE_EXTENSIONS` and `not (EXCLUDED_DIRS & set(rel_parts))`, checks `st.st_size <= MAX_SCAN_FILE_BYTES`, and yields `repo_root / rel`.
     - Falls back to `os.walk(repo_root)` (pruning `d in EXCLUDED_DIRS or d.startswith(".")`, filtering `SOURCE_EXTENSIONS` and `st.st_size <= MAX_SCAN_FILE_BYTES`) when `repo_root` is outside git.
   - **Verified lossless early-exit short-circuit**: Inspected `sync_contracts.py:944-997` and its sole caller `cmd_brief` (`sync_contracts.py:1541-1567`, rendered by `render_brief` at `L1139-1160`) — `scan_target_codebase` accumulates set membership only (`found_endpoints: set[str]`, `found_headers: set[str]`, `found_keys: set[str]`) and returns `dict[str, str]` mapping each target to `"FOUND_IN_CODE"` or `"MISSING_IN_CODE"` (never per-file hit counts or file lists). Short-circuiting the scan loop as soon as `len(found_endpoints) == len(endpoints) and len(found_headers) == len(headers) and len(found_keys) == len(payload_keys)` preserves 100% identical return values.

4. **Watermark-Pinning Test Detection on `ack` (`#2075`) & `#2437` Parity**:
   - Add `--fail-on-pinned-tests` (`action="store_true"`) to `ack` subparser and helper `detect_watermark_pinning_tests(repo_root: Path, *, prev_hub_sha: str | None, new_hub_sha: str, prev_snapshot_id: str | None, new_snapshot_id: str) -> list[dict[str, Any]]`:
     - Uses `_iter_scannable_source_files(repo_root)` filtered to test paths (`"test" in rel.lower()` or any path segment in `{"test", "tests", "__tests__"}`).
     - Filters out synthetic dummy 40-hex fixtures via `_is_synthetic_hex_sha(sha: str) -> bool` (excluding repeated/low-entropy literals with `len(set(sha)) <= 3` such as `"a" * 40`, `"0" * 40`, `"1" * 40`; repeating `2`- or `4`-char patterns `sha == sha[:2] * 20` or `sha == sha[:4] * 10`; and placeholder sequences `0123456789abcdef`, `deadbeef`, `cafebabe`, `a1b2c3d4e5f6`).
     - Classifies matches into two confidence tiers (`path`, `line`, `confidence`, `reason`):
       1. **`confidence="high"` (Condition 1 — Live-Repo Watermark Pin)**: `prev_hub_sha` (valid non-synthetic 40-hex differing from `new_hub_sha`, or its `>= 8`-char prefix paired with `contract_sync.json` / `hub_commit_sha`) or `prev_snapshot_id` (differing from `new_snapshot_id`) appears literally in the test file without `new_hub_sha` / `new_snapshot_id`; OR the test file directly references the live repository watermark path `.agents/contract_sync.json` alongside non-synthetic 40-hex SHA allow-lists omitting `new_hub_sha` (excluding isolated `tmp_path` / `tempfile` / `TemporaryDirectory` mock schema tests that do not read `repo_root / ".agents/contract_sync.json"`).
       2. **`confidence="advisory"` (Condition 2 — Heuristic Allow-List Candidate)**: The test file references `"contract_sync.json"` or `"hub_commit_sha"` alongside non-synthetic 40-hex SHA literals (`\b[0-9a-f]{40}\b`) omitting `new_hub_sha`, without `.agents/contract_sync.json` path binding or `prev_hub_sha` match and outside isolated `tmp_path` / `tempfile` scratch fixtures.
     - Emits `WARNING: WATERMARK_PINNING_TESTS_DETECTED:` with `file:line`, `confidence`, and remediation guidance to `sys.stderr` after updating `.agents/contract_sync.json`; **`--fail-on-pinned-tests` returns exit `1` strictly when `>= 1` `confidence="high"` live-repo pin is detected** (keeping `advisory`-only heuristic matches exit `0`, and default `ack` without `--fail-on-pinned-tests` exit `0`).
   - Add an `unknown -> concrete` parity regression test for `#2437` in `tests/test_asdl_sync_contracts_integration.py`, and close `#2437` (citing immutable `main` commit `5766aff2`) alongside the `19` newly resolved observations at Stage 4 post-merge via `./bin/d3nexus obs-close`.

### 6. Polyglot Impact Analysis, `diff-check` Routing & Manifest Parity (`check_code_impact.py`)

1. **Polyglot Extensions, Nested/Short-Stem Test Discovery & `NO_PAIRED_TEST_NO_REPORT` (`#0037`)**:
   - In `check_downstream_callers` (`check_code_impact.py:131-158`), expand `ignored_dirs` with `{"target", ".venv", "venv", ".astro", ".next", "__pycache__"}` and expand scanned extensions to include `(".rs", ".astro", ".tsx", ".jsx", ".mjs", ".cjs")`.
   - In `find_paired_test(root: Path, src_file: Path)` (`L245-296`):
     - Support cross-extension test lookup via `_COMPATIBLE_TEST_EXTS` (`.astro` -> `.ts`/`.tsx`/`.js`/`.jsx`/`.mjs`; `.tsx`/`.jsx`/`.ts`/`.js` -> `.ts`/`.tsx`/`.js`/`.jsx`/`.mjs`; others -> `(ext,)`), plus co-located `<stem>.test<ext>`, `<stem>.spec<ext>`, and `__tests__/<stem>.*`.
     - Derive `effective_stems`: when `stem in {"lib", "mod", "index", "__init__", "main"}` and `src_file.parent != root`, derive the owning module/crate name (`src_file.parent.name`, or `<crate_name>` normalized to snake_case from `crates/<crate>/...`); permit stems with `len(s) >= 2` (covering `jwt.rs`, `api.ts`, `ocr.rs`, `tts.rs`, `db.rs`) matched via word-boundary/import/route patterns across `tests/`, `test/`, `crates/*/tests/`, `packages/*/test*`, `features/*/test*`, and `src/**/__tests__/`.
     - For `.rs` source files, if no external integration/unit test file matches, check whether `src_file` itself contains `#[cfg(test)]` and return `src_file` as an inline Rust unit-tested module.
   - In `check_test_coverage` (`L374-388`) and `format_markdown_report` (`L512-531`):
     - When `parsed_cov is not None`: `cov_state = "MEASURED"` (including `0.0% Measured Coverage`).
     - When `parsed_cov is None` and `test_file is not None`: `cov_state = "TESTS_PRESENT_NO_REPORT"` (unchanged).
     - When `parsed_cov is None` and `test_file is None`: keep numeric `"coverage_percent": 0.0` (preserving existing API/exit-code contract) and set `"coverage_state": "NO_PAIRED_TEST_NO_REPORT"`, rendering `Unknown Coverage — No Paired/Nested Test Found, No Coverage Report` in Markdown so unmeasured files are never mispresented as measured `0.0%` report output.

2. **Annotating `sync_contracts.py diff-check` Regression Suites (`#2322`)**:
   - Add `contract_gate_tests: list[str] = field(default_factory=list)` to `ImpactReport`.
   - Add `_is_contract_diff_check_test(rel_path: str, content: str) -> bool` returning `True` when `rel_path` is a test file and `content` references `sync_contracts.py` alongside `diff-check`.
   - Populate `report.contract_gate_tests` across discovered `callers` and `coverage` paired tests; annotate matching rows in `format_markdown_report` (`## 2. Downstream Callers & Blast Radius`) with `[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]`.

3. **Workspace Manifest Parity Test Discovery (`#2323`)**:
   - Add `manifest_parity_tests: list[str] = field(default_factory=list)` to `ImpactReport` and `MANIFEST_FILENAMES = {"pubspec.yaml", "Cargo.toml", "package.json", "pnpm-workspace.yaml"}`.
   - When `files` includes any path whose basename is in `MANIFEST_FILENAMES`, run `discover_manifest_parity_tests(root: Path, manifest_files: list[Path]) -> dict[str, list[int]]`:
     - Scans repository test files (`.dart`, `.rs`, `.py`, `.ts`, `.tsx`, `.js`, `.mjs`, `.kt`, `.swift`) for literal references to the modified manifest filename (`"pubspec.yaml"`, `"Cargo.toml"`, `"package.json"`, `"pnpm-workspace.yaml"`) paired with workspace/member parity markers (`workspace`, `members`, `packages`, `kFirstPartyPackages`, `loadYaml`, `tomllib`, `workspaces`) or direct manifest file reads.
     - Merges matched `{rel_test_path: line_numbers}` into `report.callers`, populates `report.manifest_parity_tests`, associates the first matching parity test with the manifest entry in `report.coverage` (preventing false `UNPROTECTED CODE` exit `1` on tested manifests), and renders a `Manifest Parity Suites` callout in `format_markdown_report`.

## Concurrency, Locking, and Pinned Existing-Test Audit

### 1. Concurrency and Check-Then-Act Audit

- **`scripts/agy_quota.py` (`_load_sibling_module`)**: Threaded HTTP requests in `QuotaDashboardHandler` call `_load_refresh_session_module()` and `_sync_pool_quota_cache()` concurrently across worker threads. All cache lookups, `stat()` comparisons, `exec_module()` executions, and `_SIBLING_MOD_CACHE` / `sys.modules` updates run inside `_SIBLING_MOD_LOCK` (`threading.RLock()`). `exec_module(mod)` completes on a local `mod` object *before* committing `(sig, mod)` into `_SIBLING_MOD_CACHE` or `sys.modules`, eliminating check-then-act races where a second thread sees a partially initialized module.
- **`sync_contracts.py` (`cmd_ack`)**: Uncommitted-Hub git verification runs *before* `save_sync_state_atomic(repo_root, sync_state)` (`sync_contracts.py:1086-1108`, which already writes to `mkstemp` + `fsync` + `os.replace`); watermark-pinning test detection is strictly read-only after the atomic `os.replace`.
- **`audit_account_block.py` (`terminate_profile_processes`)**: Candidate PIDs from `pgrep` are re-verified via `ps -p <pid> -o command=` immediately before `os.kill(pid, signal.SIGKILL)`. If a short-lived PID exits or fails lookup between `pgrep` and `ps`, `read_pid_command` returns `""`, and `is_antigravity_profile_process("", profile_name)` fails closed (`False`), preventing recycled/unknown PID kills.
- **`.devtool/state/` Live-Store Sentinel Hygiene**: Parallel Gate 4 runs mirror `quality_active.json` and `.quality_active.lock` into the primary checkout's `.devtool/state/`. Every Section `"56"` test that snapshots `.devtool/state/` MUST exclude `("quality_active.json", ".quality_active.lock", "*.lock", "*.tmp")`, matching `tests/test_erif_worktree_and_bookkeeping_integration.py:38-43`.

### 2. Pinned Existing-Test Audit

| Existing Test File & Line | Pinned Assertion Today | Impact of Design & Planned Action |
|---|---|---|
| `skills/audit-account-block/resources/scripts/test_audit_account_block.py:192-215` (`test_audit_detects_proto_summaries_and_missing_terminal_env`) | Writes non-UUID `"mock_proto_data"` to `agyhub_summaries_proto.pb` and asserts `stale_proto_summaries == True`. | **Preserved 100% green**: `is_proto_summaries_stale` continues returning `True` on non-empty `.pb` blobs lacking valid local UUIDs, while `#0040` fixes `print_audit_report` (`L1063`) and `#2061` adds `.pb` conversations to `local_convs`. |
| `skills/audit-account-block/resources/scripts/test_audit_account_block.py:315-330` (`test_audit_detects_base64_signed_out_oauth_token`) | Inserts base64 `authState{"state":"signedOut"}` into `state.vscdb` *without* `google.google-antigravity` (`lastLoginUsername`) or `antigravity.authSync`, asserting `identity_bleed == True`. | **Preserved 100% green**: `#2062` exempts `signedOut` sentinels *only* when `has_verified_isolated_identity` holds (`lastLoginUsername` is non-host and primary auth agrees / no conflict). Unauthenticated `signedOut` rows without isolated identity still flag `identity_bleed == True`. |
| `skills/doc_quality_check/resources/scripts/test_check_document.py:63-74` (`test_required_toc_reports_an_unlisted_plan_task`) | Asserts `### Task 1: Build it` requires a ToC link under `--require-toc`. | **Preserved 100% green**: `^###\s+Task\s+\d+\b` matches `### Task 1: Build it` while excluding prose headings like `### Task Contract Additions` (`#2397`). |
| `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py:243,438,476,533,546,549,568,590,617` & `tests/test_phase3_watchdog_se12_and_c7.py:1092,1241` | Run `ack` on non-git `TemporaryDirectory` Hub fixtures. | **Preserved 100% green**: `inspect_hub_git_state` enforces uncommitted-Hub rejection only when `git -C <contract_dir> rev-parse --is-inside-work-tree` is `true`. |
| `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py:1025-1028` (`test_cdg_ec_05`) | Appends `\n<!-- satellite sync -->\n` to git-initialized `hub_domain / "api_contract.md"` *without* committing Hub, then runs Satellite `ack` without `--allow-uncommitted-hub`. | **Expected 1-line fixture update (disclosed)**: Commit the Hub edit (`self._commit_all(self.repo_root, "Hub satellite sync")`) before `sat_dir` runs `ack` so `test_cdg_ec_05` models a real committed Hub update, while dedicated `#2211` tests verify uncommitted-Hub rejection and `--allow-uncommitted-hub`. |
| `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py:563-565` (`test_syc_st_02`) & `494-514` (`test_syc_st_01`) | `test_syc_st_02` asserts `check --strict` returns exit `1` when unacked RFCs remain; `test_syc_st_01` modifies `api_contract.md` + `gaps_and_rfcs.md` and asserts `"DRIFT_DETECTED"`. | **Preserved 100% green**: `PENDING_RFCS` still exits `1` under `--strict` (`test_syc_st_02`), and true file modifications still emit `"DRIFT_DETECTED"` (`test_syc_st_01`). |
| `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py:294` & `tests/test_v142_review_contracts_and_title.py:288,358` | Call `scan_target_codebase` on non-git `tmp_path` directories. | **Preserved 100% green**: `_iter_scannable_source_files` falls back cleanly to bounded `os.walk` whenever `repo_root` is not a git worktree. |
| `skills/impact-analysis/resources/scripts/test_check_code_impact.py:131-141,199-213` | Assert `coverage_percent == 0.0`, `has_test_file == False`, and key Markdown section headers when no paired test exists. | **Preserved 100% green**: `coverage_percent` remains `0.0` while `coverage_state` becomes `"NO_PAIRED_TEST_NO_REPORT"`, and all Markdown section headings remain intact. |
| `tests/test_check_quota_dynamic_provider_tiers.py:1157,1170,1254-1261` | Assert `captured_status[0]["server_code_mtime"] == agy_quota.SERVER_STARTUP_MTIME` (`int`) and monkeypatch `SERVER_STARTUP_MTIME = 1` before `_check_and_schedule_hot_reload`. | **Preserved 100% green**: `SERVER_STARTUP_MTIME` remains an `int` initialized from `compute_server_code_mtime()`, and `_check_and_schedule_hot_reload` compares `compute_server_code_mtime() != SERVER_STARTUP_MTIME`. |

### 3. Worst-Case Numeric Safety Bounds

- **`scan_target_codebase` (`#2358`)**: Bounded by `git ls-files -z --cached --others --exclude-standard` (`timeout=10s`) + `SOURCE_EXTENSIONS` filter + `MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024` (`2 MiB`). Worst case on a monorepo with `5,000` non-ignored source files of average size `16 KiB` (and `200,000` `.gitignore`d files in `.venv/` and `data/`): git skips ignored directories without entry traversal (`< 0.05s`), Python stats `5,000` paths (`~0.05s`) and scans `~80 MiB` (`< 1.5s`, or hard worst-case if `50` files hit the `2 MiB` ceiling = `100 MiB`, `< 2.0s`), strictly bounded well under the `120s` tool timeout.
- **`agy_quota.py` (`compute_server_code_mtime`, `#2034`)**: Calls `stat()` on a fixed list of `6` watched kit files per status/reload check (`6` syscalls, `< 0.2 ms` worst-case latency).
- **`check_document.py` (`--check-tracked-links`, `#2364`)**: Resolves `git rev-parse --show-toplevel` once per document and populates `_TRACKED_INDEX_CACHE[resolved_root]` via a single `git -C <resolved_root> ls-files -z` subprocess per repository (`O(1)` git subprocesses across `N` links in `M` documents; `< 50 ms` worst case even for `500` links).

## Proposed Wave and Work-Unit Breakdown

All work units remain strictly confined to the 6 isolated subsystems and Section `"56"` of `scripts/verify.sh` (zero overlap with Sub-Epic C1b Section `"54"` or Wave C2a/C2b Section `"55"`):

| Wave | Work Unit | Scoped Production & Reference Files | Suite Registered in `scripts/verify.sh` Section `"56"` | Observations Covered |
|---|---|---|---|---|
| **Wave 1** (Parallel) | **WU-01**: Account-Block Safety & Visual Companion Daemon Lifecycle | `skills/audit-account-block/resources/scripts/audit_account_block.py`, `skills/audit-account-block/references/profile-isolation-and-remediation.md`, `skills/dev-brainstorming/scripts/start-server.sh`, `skills/dev-brainstorming/visual-companion.md` | `tests/test_asdl_account_block_and_companion_integration.py` (plus existing `test_audit_account_block.py`) | `#2061`, `#2062`, `#0051`, `#0040`, `#2316`, `#2425` |
| **Wave 1** (Parallel) | **WU-02**: Document Linter Hardening & Quota Daemon Sibling Hot-Reload | `skills/doc_quality_check/resources/scripts/check_document.py`, `scripts/agy_quota.py` | `tests/test_asdl_check_document_and_quota_reload_integration.py` (plus existing `test_check_document.py`) | `#0047`, `#2032`, `#2175`, `#2364`, `#2397`, `#2034` |
| **Wave 2** (Parallel) | **WU-03**: Shared-Contract Uncommitted-Hub Gate, `PENDING_RFCS`, Fast Scan & Pin Detection | `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`L1026-1027` fixture commit) | `tests/test_asdl_sync_contracts_integration.py` | `#2211`, `#2224`, `#2358`, `#2075`, `#2437` (`unknown -> concrete` parity) |
| **Wave 2** (Parallel) | **WU-04**: Polyglot Impact Analysis, `diff-check` Routing & Manifest Parity Discovery | `skills/impact-analysis/resources/scripts/check_code_impact.py` | `tests/test_asdl_check_code_impact_integration.py` (plus existing `test_check_code_impact.py`) | `#0037`, `#2322`, `#2323` |
| **Wave 3** (Serial Final) | **WU-05**: Section `"56"` Registration & Tier C End-to-End Acceptance | `scripts/verify.sh` (Section `"56"` only) | `tests/test_asdl_e2e_acceptance_integration.py` (`doc_relevant=True`) | End-to-end acceptance across all `20` observations (Stage 4 post-merge `./bin/d3nexus obs-close`) |

## Verification Strategy

- **Tier 1 (Per-Work-Unit Scoped TDD)**: Each work unit executes `RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C` via `run_task_checks.py` over its dedicated `tests/test_asdl_*_integration.py` suite plus its existing skill-local unit suite (`test_audit_account_block.py`, `test_check_document.py`, `test_sync_contracts.py`, `test_check_code_impact.py`, `tests/test_agy_quota.py`), using `@pytest.mark.parametrize` and excluding `("quality_active.json", ".quality_active.lock", "*.lock", "*.tmp")` from any `.devtool/state/` snapshots:
  1. **`WU-01` (`tests/test_asdl_account_block_and_companion_integration.py`)**: Native `.pb` trajectory preservation under `--audit` and `--fix` (`#2061`); `> 0` foreign-trajectory report gate (`#0040`); benign `authStateWithContextSentinelKey` (`signedOut`) exemption vs host/cross-profile bleed and locked-keychain non-interactive `show-keychain-info` + `unlock-keychain -p` fail-closed skip without calling `find-generic-password` (`#2062`); narrow Antigravity binary allowlist sparing Docker VMs and third-party LSPs (`yaml-language-server`, `dart language-server`) while fencing `language_server_macos` / `/.gemini/.../language_server` (`#0051`); and `ANTIGRAVITY_AGENT` auto-foreground + empty `BRAINSTORM_OWNER_PID` handling in `start-server.sh` (`#2316`, `#2425`).
  2. **`WU-02` (`tests/test_asdl_check_document_and_quota_reload_integration.py`)**: `stateDiagram-v2` transition lexer lint catching `;`, `--`, `->` while passing `state "Sync: A --> B; retry" as S1` declarations (`#0047`); `file:///` URI link resolution with `#L10-L20` anchors (`#2032`); CommonMark ```` ``` ```` / ```` ```` ```` / `~~~` fence-aware `--require-toc` (`#2175`); `^###\s+Task\s+\d+\b` narrowing (`#2397`); `O(1)` cached `git ls-files -z` `--check-tracked-links` across `.resolve()`-canonicalized `/var` -> `/private/var` worktree symlinks (`#2364`); and thread-safe `(resolved_path, st_mtime_ns, st_size)` hot-reload + composite `compute_server_code_mtime()` across stateless sibling modules in `scripts/agy_quota.py` (`#2034`).
  3. **`WU-03` (`tests/test_asdl_sync_contracts_integration.py`)**: Satellite `shared-contracts` symlink dereferencing (`contract_dir.resolve()`) to `hub_toplevel` with `cmd_ack` fail-closed on uncommitted Hub edits, `--allow-uncommitted-hub` override, and `git -C <hub_toplevel> show <sha>:shared-contracts/<domain>/<file>` reproducibility warnings in `check` / `diff-check` (`#2211`); `PENDING_RFCS` vs `DRIFT_DETECTED` status and `strict_failure_reason` (`#2224`); `git ls-files -z --cached --others --exclude-standard` + `2 MiB` cap + lossless set-membership early exit ignoring `.venv`/`data` (`#2358`); synthetic 40-hex fixture filtering (`"a" * 40` and `tmp_path` mocks ignored, `confidence="high"` vs `confidence="advisory"` gating `--fail-on-pinned-tests`) (`#2075`); and `unknown -> concrete` nullable JSON field parity (`#2437`).
  4. **`WU-04` (`tests/test_asdl_check_code_impact_integration.py`)**: `.rs`/`.astro`/`.tsx`/`.jsx` caller scans, cross-extension + short-stem (`jwt.rs`, `api.ts`) + inline `#[cfg(test)]` nested test discovery, and `NO_PAIRED_TEST_NO_REPORT` vs measured `0.0%` reporting (`#0037`); `contract_gate_tests` tagging for `sync_contracts.py diff-check` suites (`#2322`); and `manifest_parity_tests` discovery for `pubspec.yaml`, `Cargo.toml`, `package.json`, and `pnpm-workspace.yaml` (`#2323`).
- **Tier 2, Tier 3 & Stage 4 Post-Merge Closure (Section `"56"` in `scripts/verify.sh` & Gate 4)**:
  - Register all five `tests/test_asdl_*_integration.py` suites under Section `"56"` in `scripts/verify.sh` (`test_asdl_e2e_acceptance_integration.py` marked `True` for fast-mode inclusion).
  - Run `bash scripts/verify.sh --static-only` / `bash scripts/verify.sh` and full Gate 4 (`d3nexus prove-tests`, `audit_epic.py --require-proof`, `check_bdd_traceability.py tests --results`, `@quality_check --profile epic`) in Stage 3.
  - Defer closing all `20` observations (`0037, 0040, 0047, 0051, 2032, 2034, 2061, 2062, 2075, 2175, 2211, 2224, 2316, 2322, 2323, 2358, 2364, 2397, 2425`, plus `2437` citing `5766aff2`) to **Stage 4 post-merge** on `main` via `./bin/d3nexus obs-close`, avoiding volatile pre-rebase feature-branch SHAs in `skill-observations/observation-log/`.

## Risks and Dependencies

- **Concurrent Sibling Epics & Stage 4 `scripts/verify.sh` Tail-Rebase Sequencing**: Sub-Epic C1b (Section `"54"`, modifying `scripts/_process_safety.py`, `agy_dispatch.py`, `dev_config.py`, `manage_worker_pool.py`, `lifecycle_runner.py`, `full_auto_mode.py`, `resume_context.py`, `worktree_gc.py`) and Wave C2a/C2b (Section `"55"`, modifying `check_epic_readiness.py`, `check_task_contract.py`, and quality-gate cache/load suites) may merge before or after this epic. Zero production/doc file overlap exists outside `scripts/verify.sh`, where appending Section `"56"` to the `SUITES` list tail (`scripts/verify.sh:761-767`) shares the exact tail insertion point with concurrent Section `"54"` (C1b) and Section `"55"` (C2b); whichever epic lands later performs a trivial ordered tail rebase (`"53" -> "54" -> "55" -> "56"`). Never touch `.vscode/settings.json` or `skills/check-quota/resources/dashboard/quota_dashboard.html`.
- **Rebase-Safe Post-Merge Observation Closure (`./bin/d3nexus obs-close`)**: Following the exact Stage 4 convention of Sub-Epic C1b and Wave C2b, `WU-05` makes zero edits inside `skill-observations/observation-log/` on the feature branch; all `20` observations are closed on `main` immediately after Stage 4 merge via `./bin/d3nexus obs-close` (with `#2437` citing `5766aff2` + `tests/test_asdl_sync_contracts_integration.py`) so recorded SHAs remain permanent across rebases.
- **Cross-Family Reviewer Independence (`dev_config.py status`)**: Verified via `python3 scripts/dev_config.py status` — authoring persona `ai_architect_reviewer` uses `gemini-4-carbon-high` (`google` family), while configured external review priority is `codex` (`gpt-6.1-sol`), `claude` (`opus`), `kiro` (`claude-opus-5.5`), and `agy` (`claude-opus-5-5-high`), providing 100% cross-family reviewer independence (`openai` / `anthropic` vs `google`).
- **Headless macOS Keychain Safety (Zero `SecurityAgent` Modals)**: `_resolve_profile_primary_email` invokes `security` only when `<profile>.keychain-db` physically exists on disk, checks `security show-keychain-info` first, unlocks strictly non-interactively with `-p <kc_pass>`, and skips `find-generic-password` whenever the keychain remains locked (`stdin=subprocess.DEVNULL`, `timeout=2`), guaranteeing zero interactive `SecurityAgent` GUI password popups across 27+ profiles and deterministic headless CI/test runs.

## Non-Goals

- Modifying `check_epic_readiness.py` or `check_task_contract.py` (reserved for sibling Wave C2a to maintain zero file overlap; `--check-tracked-links` is exposed cleanly on `check_document.py` for Wave C2a consumption).
- Modifying `scripts/_process_safety.py`, `skills/dev-lifecycle/references/governance-checklists.md`, `skills/dev-brainstorming/SKILL.md`, or `skills/dev-designer/SKILL.md` (owned by sibling Sub-Epic C1b / Wave C2b).
- Executing external project test runners (`pytest`, `flutter test`, `cargo test`) inside `sync_contracts.py ack` (detection is performed statically in `< 150 ms` with warnings and opt-in `--fail-on-pinned-tests`).
- Adding any new UI features or HTML changes to `quota_dashboard.html` or `agy_quota.py` beyond `#2034` sibling-module `(st_mtime_ns, st_size)` hot-reload and composite code fingerprinting.

## Shipped Announcement

Multi-profile account audits now preserve native protobuf conversations, recognize normal isolated sign-out placeholders without false identity-bleed alarms, and fence only genuine Antigravity processes without risking Docker or virtual machines. Visual brainstorming sessions stay alive across turns on ephemeral-shell agent harnesses, and the quota dashboard automatically reloads updated helper modules after branch upgrades without manual restarts. Document checks now catch Mermaid state-transition syntax bugs, resolve local file URI links, ignore headings inside code examples, and flag links to untracked files before clean worktree runs fail. Shared-contract synchronization refuses uncommitted upstream edits, separates pending backlog entries from real file drift, scans large repositories in seconds, and pairs with polyglot impact analysis across Rust, Astro, TypeScript, and workspace manifests.

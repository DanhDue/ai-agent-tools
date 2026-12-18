# Account-Block Safety, Visual Companion Stability, Document Linter Hardening, Quota Hot-Reload, Shared Contracts, and Polyglot Impact Analysis High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `account_safety_doc_linter_and_shared_contracts`
- **Status**: Queued (backlog) — behind `dispatch_supervision_pool_and_full_auto_safety`
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.47.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Account-Block Safety, Visual Companion Daemon Stability, Document Linter Hardening, Quota Hot-Reload, Shared Contracts, and Polyglot Impact Analysis](2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Wave C3a+C4c (`C-B3-14` + `C-B3-12`) consolidates `20` open field observations (`#0037`, `#0040`, `#0047`, `#0051`, `#2032`, `#2034`, `#2061`, `#2062`, `#2075`, `#2175`, `#2211`, `#2224`, `#2316`, `#2322`, `#2323`, `#2358`, `#2364`, `#2397`, `#2425`, `#2437`) across six strictly isolated kit subsystems that have zero production/doc file overlap with concurrent Sub-Epic C1b (Section `"54"`) and Wave C2a/C2b (Section `"55"`):

1. **Multi-profile account-block data loss, false-positive `HIGH` alerts, interactive Keychain popup hazards, and unsafe process fencing (`Obs 2061, 2062, 0051, 0040`)**: `audit_account_block.py` scans only `.db` files in `collect_profile_local_conversations`, causing `--fix` to delete valid native `<uuid>.pb` conversation summaries and `agyhub_summaries_proto.pb`; flags benign `authStateWithContextSentinelKey` (`"state":"signedOut"`) placeholders as `HIGH` `identity_bleed` on verified isolated profiles while calling `security find-generic-password ... -g` without checking lock state (`remediate_single_profile` `L841-844`), risking lingering macOS `SecurityAgent` GUI modals; prints contradictory `0 foreign trajectories` when `stale_conversation_count == 0` and only `stale_proto_summaries` is true; and uses broad path-substring process matching rather than a narrow Antigravity binary allowlist.
2. **Visual Companion daemon reaping in ephemeral agent shells (`Obs 2316, 2425`)**: `skills/dev-brainstorming/scripts/start-server.sh` does not auto-enable `--foreground` under `ANTIGRAVITY_AGENT` and unconditionally computes `BRAINSTORM_OWNER_PID` from `$PPID` even in `--foreground` mode (overwriting caller-supplied `BRAINSTORM_OWNER_PID=""`), causing `server.cjs` to exit at the 60-second `ownerAlive()` check after ephemeral command wrappers terminate.
3. **Mechanical Markdown and Mermaid linter blind spots and false positives (`Obs 0047, 2032, 2175, 2364, 2397`)**: `check_document.py` misses `stateDiagram-v2` post-colon transition lexer errors (`;`, `--`, `->`), treats `file:///absolute/path#L10-L20` URIs as broken relative paths, counts `##` and `###` headings inside ```` ``` ```` / ```` ```` ```` / `~~~` CommonMark fenced code blocks during `--require-toc` and `heading_structure`, over-matches `### Task Contract Additions` prose headings under `^###\s+Task\s+`, and lacks an opt-in `--check-tracked-links` worktree-safety flag.
4. **Stale in-memory sibling modules in the `check-quota` daemon (`Obs 2034`)**: Long-lived `scripts/agy_quota.py` HTTP server processes permanently cache `refresh_session.py`, `agy_profile_pool.py`, and `_process_safety.py` without `(resolved_path, st_mtime_ns, st_size)` invalidation and exclude watched sibling modules from `SERVER_STARTUP_MTIME`.
5. **Shared-contract watermark fragility and `> 120s` codebase scans (`Obs 2211, 2224, 2358, 2075, 2437`)**: `sync_contracts.py ack` accepts uncommitted Hub edits alongside a Hub `HEAD` SHA that lacks them and does not dereference Satellite `shared-contracts/<domain>` symlinks to the Hub git toplevel; `cmd_check` conflates `PENDING_RFCS` with `DRIFT_DETECTED`; `scan_target_codebase` traverses `.venv/` and `data/` via unbounded `os.walk`; `cmd_ack` does not detect tests pinning old Hub SHAs or `.agents/contract_sync.json`; and `#2437` (resolved in code on `main` by `5766aff2`) awaits `unknown -> concrete` parity coverage in Section `"56"` and Stage 4 archival.
6. **Polyglot blind spots and misclassified callers in `check_code_impact.py` (`Obs 0037, 2322, 2323`)**: `check_code_impact.py` omits `.rs`, `.astro`, `.tsx`, `.jsx`, `.mjs`, and `.cjs` callers, misses cross-extension, crate-level, inline Rust `#[cfg(test)]`, and short-stem (`2 <= len(stem) <= 3`) paired tests, conflates absent tests without coverage reports (`NO_PAIRED_TEST_NO_REPORT`) with measured `0.0%` coverage, fails to annotate `sync_contracts.py diff-check` regression gates (`contract_gate_tests`), and misses workspace-manifest parity suites (`manifest_parity_tests`) when `pubspec.yaml`, `Cargo.toml`, `package.json`, or `pnpm-workspace.yaml` changes.

## Goals and Non-Goals

### Goals

1. **Account-Block Data Preservation, Headless Keychain Parity, Executable-Only Binary Allowlist & Visual Companion Lifecycle (`Obs 2061, 2062, 0051, 0040, 2316, 2425`)**: Accept `.endswith((".db", ".pb"))` in `collect_profile_local_conversations`, gate `"<N> foreign trajectories"` on `stale_conversation_count > 0`, disambiguate `authStateWithContextSentinelKey` (`signedOut`) via headless metadata-check + unconditional `unlock-keychain -p` `_resolve_profile_primary_email` (never relying on `show-keychain-info`), enforce `is_antigravity_profile_process` by extracting the executable token (`_extract_executable_and_args`) and matching **executable identity** against trusted Antigravity binary paths (never argument paths), and harden `start-server.sh` + `visual-companion.md` for `ANTIGRAVITY_AGENT` auto-foregrounding and empty `BRAINSTORM_OWNER_PID` handling.
2. **CommonMark Fence-Aware Document Linter, `file:///`, `--check-tracked-links`, `stateDiagram-v2` Lint & Bytecode-Fresh Transactional Quota Hot-Reload (`Obs 0047, 2032, 2175, 2364, 2397, 2034`)**: Unify `_iter_fence_states` across `check_document.py`, narrow plan-task ToC checks to `^###\s+Task\s+\d+\b`, lint `stateDiagram-v2` transition labels while skipping `state "..." as <id>` declarations, resolve `file:///` URIs, add git-index `(st_mtime_ns, st_size)`-keyed `O(1)` `--check-tracked-links`, and add thread-safe `_load_sibling_module` (compiling fresh `read_bytes()` source to bypass stale 1s `.pyc` caches with transactional `sys.modules` rollback for Python 3.9 `@dataclass` compatibility) + composite `compute_server_code_mtime()` to `scripts/agy_quota.py`.
3. **Committed-Hub Shared-Contract Watermarks, Container/Domain Symlink Topology, `PENDING_RFCS`, Bounded `git ls-files -z` Scan & Tiered Pin Audit (`Obs 2211, 2224, 2358, 2075, 2437`)**: Extend `resolve_topology` and `resolve_default_domain` for Satellite container symlinks (`<resolved_target>/<domain>`) alongside domain symlinks, dereference `contract_dir.resolve()` to `hub_toplevel` in `sync_contracts.py` (`cmd_ack` single-read committed-byte binding failing closed on dirty or interleaved Hub edits unless `--allow-uncommitted-hub`, plus `git show <sha>:<repo_rel_path>` reproducibility warnings in `check` and `diff-check`), split `PENDING_RFCS` from `DRIFT_DETECTED`, accelerate `scan_target_codebase` via `git ls-files -z --cached --others --exclude-standard` + `2 MiB` cap + lossless early exit, add synthetic-SHA-filtered `detect_watermark_pinning_tests` (`--fail-on-pinned-tests` strictly on `confidence="high"`), and verify `#2437` `unknown -> concrete` parity.
4. **Polyglot Impact Analysis, Symbol-Independent `contract_gate_tests` & `manifest_parity_tests` (`Obs 0037, 2322, 2323`)**: Add `.rs`/`.astro`/`.tsx`/`.jsx`/`.mjs`/`.cjs` caller scanning, cross-extension + crate/module + inline `#[cfg(test)]` + import-scoped short-stem (`2 <= len(s) <= 3`) test pairing, `NO_PAIRED_TEST_NO_REPORT` vs measured `0.0%` coverage states, symbol-independent `discover_contract_gate_tests` (`contract_gate_tests`) for subprocess-only `sync_contracts.py diff-check` suites, and `manifest_parity_tests` discovery for workspace manifests.
5. **Section `"56"` Integration Verification & Rebase-Safe Stage 4 Closure**: Register all five `tests/test_asdl_*_integration.py` suites under Section `"56"` of `scripts/verify.sh` and defer closing all `20` observations to Stage 4 post-merge `./bin/d3nexus obs-close` on `main`.

### Non-Goals

- Modifying `check_epic_readiness.py` or `check_task_contract.py` (reserved for sibling Wave C2a to maintain zero file overlap; `--check-tracked-links` is exposed cleanly on `check_document.py` for Wave C2a consumption).
- Modifying `scripts/_process_safety.py`, `skills/dev-lifecycle/references/governance-checklists.md`, `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, `.vscode/settings.json`, or `skills/check-quota/resources/dashboard/quota_dashboard.html`.
- Spawning external project test runners (`pytest`, `flutter test`, `cargo test`) inside `sync_contracts.py ack` (watermark-pinning test detection is strictly static and completes in `< 150 ms`).

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Account Safety and Visual Companion (task_01)"]
        AAB["audit_account_block.py + profile-isolation-and-remediation.md"]
        VC["start-server.sh + visual-companion.md"]
    end

    subgraph W1B["Wave 1B: Document Linter and Quota Hot-Reload (task_02)"]
        CDOC["check_document.py: fence-aware ToC, Task N, file URI, tracked links, stateDiagram-v2"]
        AQ["scripts/agy_quota.py: _load_sibling_module + compute_server_code_mtime"]
    end

    subgraph W2A["Wave 2A: Shared-Contract Sync Hardening (task_03)"]
        SC["sync_contracts.py + test_sync_contracts.py amend"]
    end

    subgraph W2B["Wave 2B: Polyglot Impact Analysis (task_04)"]
        CCI["check_code_impact.py: polyglot pairing, NO_PAIRED_TEST_NO_REPORT, gates, manifests"]
    end

    subgraph W3["Wave 3: Section 56 Registration and E2E Acceptance (task_05)"]
        V56["scripts/verify.sh Section 56 + test_asdl_e2e_acceptance_integration.py"]
    end

    AAB --> SC
    VC --> SC
    CDOC --> CCI
    AQ --> CCI
    SC --> V56
    CCI --> V56
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| `.db`/`.pb` trajectory ownership, `signedOut` OAuth sentinel parity, headless Keychain probing, narrow Antigravity binary allowlist, or foreign-trajectory report rendering | `skills/audit-account-block/resources/scripts/audit_account_block.py`, `skills/audit-account-block/references/profile-isolation-and-remediation.md` | `tests/test_asdl_account_block_and_companion_integration.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py` |
| `ANTIGRAVITY_AGENT` auto-foregrounding or `BRAINSTORM_OWNER_PID` lifecycle handling in Visual Companion | `skills/dev-brainstorming/scripts/start-server.sh`, `skills/dev-brainstorming/visual-companion.md` | `tests/test_asdl_account_block_and_companion_integration.py` |
| CommonMark fence-aware ToC/headings, `^###\s+Task\s+\d+\b`, `stateDiagram-v2` transition lexer lint, `file:///` links, or git-index-keyed `--check-tracked-links` | `skills/doc_quality_check/resources/scripts/check_document.py` | `tests/test_asdl_check_document_and_quota_reload_integration.py`, `skills/doc_quality_check/resources/scripts/test_check_document.py` |
| Thread-safe `(resolved_path, st_mtime_ns, st_size)` sibling helper reload or composite `compute_server_code_mtime()` | `scripts/agy_quota.py` | `tests/test_asdl_check_document_and_quota_reload_integration.py`, `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py` |
| Uncommitted-Hub `ack` guard, Satellite symlink dereferencing, `PENDING_RFCS` status, `git ls-files -z` `2 MiB` scan, or tiered watermark-pinning test detection | `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` | `tests/test_asdl_sync_contracts_integration.py`, `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` |
| Polyglot caller/test discovery, import-scoped `2–3` char stems, `NO_PAIRED_TEST_NO_REPORT`, `contract_gate_tests`, or `manifest_parity_tests` | `skills/impact-analysis/resources/scripts/check_code_impact.py` | `tests/test_asdl_check_code_impact_integration.py`, `skills/impact-analysis/resources/scripts/test_check_code_impact.py`, `tests/test_dtrp_design_risks_unit.py` |
| Section `"56"` integration suite registration or cross-subsystem acceptance | `scripts/verify.sh`, `tests/test_asdl_e2e_acceptance_integration.py` | `tests/test_asdl_e2e_acceptance_integration.py`, `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Account-Block Safety & Visual Companion Daemon Lifecycle (`task_01`)

- **`skills/audit-account-block/resources/scripts/audit_account_block.py` (`L125-L160`, `L241-L255`, `L304-L317`, `L408-L483`, `L529-L535`, `L740-L770`, `L815-L862`, `L1060-L1070`, `LCD-1`)**:
  - Preserve all public helper names and signatures imported by `scripts/remediate_profiles.py:26-34` (`collect_profile_local_conversations`, `convert_symlinks_to_relative`, `find_absolute_symlinks`, `find_rogue_symlinks`, `is_proto_summaries_stale`, `is_valid_profile_dir`, `terminate_profile_processes(profile_name: str) -> tuple[list[int], bool]`).
  - `collect_profile_local_conversations(p_dir: str) -> set[str]`: accept `f.endswith((".db", ".pb"))` and record `f[:-3]` across all six `NATIVE_CONV_REL_DIRS`.
  - `print_audit_report(report: dict)`: append `f"{data['stale_conversation_count']} foreign trajectories"` strictly when `data["stale_conversation_count"] > 0` (preserving `"Stale proto cache (agyhub_summaries_proto.pb)"` when `stale_proto_summaries` is `True`).
  - `_resolve_profile_primary_email(p_dir: str, profile_name: str) -> str | None`: check `.gemini/jetski-standalone-oauth-token` (`id_token_email`) first; otherwise, when `Library/Keychains/<profile_name>.keychain-db` is a physical non-symlink file (`profile_name not in ("danhdue", "default")`), never trust `security show-keychain-info` (`SecKeychainCopySettings` succeeds on locked keychains) — instead check public item existence via `security find-generic-password -s gemini <kc_path>` (no `-w`/`-g`, `stdin=subprocess.DEVNULL, timeout=2`), run `security unlock-keychain -p <kc_pass> <kc_path>` (`AGY_KEYCHAIN_PASS` / `KC_PASS`) unconditionally before any secret read, and return `None` immediately **without** calling `find-generic-password -w` if `not kc_pass` or `unlock-keychain -p` returns non-zero; decode `go-keyring-base64:` JSON `id_token_email` only after `unlock-keychain -p` exits `0`, returning `None` quietly on relock or access-denial errors.
  - `_classify_oauth_token_row(raw_val: str, profile_name: str) -> dict[str, bool]`: return `{"host_email_bleed": ..., "has_signed_out": ..., "is_context_sentinel": ...}` across raw and base64-decoded text. Compute `has_verified_isolated_identity` from non-host `last_user` (`agy.onboarding.lastLoginUsername`) plus matching `primary_email` (or `primary_email is None` with `antigravity.authSync` / `is_context_sentinel`); exempt benign `signedOut` sentinels when `has_verified_isolated_identity` holds while flagging host email bleed, cross-profile `primary_email != last_user` mismatches, and unauthenticated `signedOut` rows (`test_audit_account_block.py:315-330`). Reuse the same predicate in `remediate_single_profile`.
  - `_extract_executable_and_args(command_line: str) -> tuple[str, list[str]]` + `ANTIGRAVITY_APP_BUNDLE_MARKERS` + `_ANTIGRAVITY_TRUSTED_EXE_RE` + `ANTIGRAVITY_BINARY_ALLOWLIST` + `_FALLBACK_PROTECTED_SUBSTRINGS` + `is_antigravity_profile_process(command_line: str, profile_name: str) -> bool`: fail closed (`False`) on empty `command_line` or `exe_path`, require exact profile boundary (`antigravity_homes/<profile>(?:/|\s|$|["'])` or `\bAGY_PROFILE=<profile>(?:\s|$|["'])`), reject Docker/VM/hypervisor markers, and validate **executable identity (`exe_path`) strictly separately from `argv[1:]` arguments** so `python3` or `yaml-language-server` jobs opening files under `.gemini/antigravity/` never pass. Update `skills/audit-account-block/references/profile-isolation-and-remediation.md` (`L54-L75`, `L160-L166`).
- **`skills/dev-brainstorming/scripts/start-server.sh` (`L62-L75`, `L105-L120`) & `skills/dev-brainstorming/visual-companion.md` (`L50-L70`)**:
  - Auto-enable `FOREGROUND="true"` when `[[ -n "${ANTIGRAVITY_AGENT:-}" && "$FOREGROUND" != "true" && "$FORCE_BACKGROUND" != "true" ]]`.
  - Honor caller-supplied `BRAINSTORM_OWNER_PID` via `${BRAINSTORM_OWNER_PID+x}` (including empty `""`), set `OWNER_PID=""` when `FOREGROUND == "true"` and unset by caller, and set `OWNER_PID=""` (never `$PPID` or `1`) when background `ps -o ppid= -p "$PPID"` is empty or `<= 1`. Document Antigravity `run_command(..., IsDaemon=true)` + `--foreground` in `visual-companion.md`.

### 2. Document Linter Hardening & Quota Daemon Sibling Hot-Reload (`task_02`)

- **`skills/doc_quality_check/resources/scripts/check_document.py` (`L46-L212`, `L263-L273`, `L350-L395`, `LCD-2`, Guardrail #1)**:
  - `_iter_fence_states(raw_lines: list[str]) -> tuple[list[tuple[int, str]], bool]`: CommonMark backtick/tilde fence tracker (`` ^ {0,3}(`{3,}|~{3,})(.*)$ ``, closing only on matching char with `len >= len(open_fence)` and whitespace-only trailing characters), shared across `strip_code`, fence-balance checks, `headings`, `require_toc`, and `heading_structure`.
  - Narrow `require_toc` plan-task heading detection from `r"^###\s+Task\s+"` to `r"^###\s+Task\s+\d+\b"`.
  - In `stateDiagram-v2` fenced blocks, ignore `%%` comments, `note left/right of` lines, and `state` declaration/alias lines (`r'^state\s+(?:"[^"]*"|\S+)(?:\s+as\s+\w+)?\b'`); on remaining `r"^.+?-->.+?:\s*(.+)$"` transition lines, report post-colon `;`, `->`, and `--` tokens.
  - `_resolve_local_link_target(doc_path: pathlib.Path, link: str) -> tuple[pathlib.Path | None, str | None]`: exempt `http://`, `https://`, `mailto:`, `conversation://`, and `<placeholder>` links; parse `file://` URIs via `urllib.parse.urlparse` + `unquote` (rejecting non-empty non-`localhost` netlocs, stripping `#...` fragments, and checking `target.exists()`).
  - Add `--check-tracked-links` (`check_file(..., check_tracked_links: bool = False)`) backed by `_GIT_INDEX_PATH_CACHE: dict[pathlib.Path, pathlib.Path]` (`git -C <resolved_root> rev-parse --git-path index`) and `_TRACKED_INDEX_CACHE: dict[tuple[pathlib.Path, int, int], frozenset[str]]` keyed by `(resolved_root, idx_mtime_ns, idx_size)` (Guardrail #1) populated via a single `git -C <resolved_root> ls-files -z` call per index state over `.resolve()`-canonicalized paths (also accepting git-tracked lexical symlinks inside `resolved_root`).
- **`scripts/agy_quota.py` (`L41-L45`, `L67-L89`, `L4490-L4508`, `L5583-L5596`, `L6245-L6262`, `L6335-L6345`, `LCD-2`)**:
  - Add `_SIBLING_MOD_LOCK = threading.RLock()`, `_SIBLING_MOD_CACHE`, and `_load_sibling_module(mod_name: str, candidates: Sequence[Path], *, register_sys_modules: bool = True) -> Any` keyed by `(str(cand.resolve()), st.st_mtime_ns, st.st_size)`: reads fresh bytes via `resolved_cand.read_bytes()` and compiles `compile(source_bytes, str(resolved_cand), "exec")` (bypassing stale 1-second `__pycache__/*.pyc` bytecode on same-second same-size edits), binds `sys.modules[mod_name] = mod` transactionally inside `_SIBLING_MOD_LOCK` during `exec(code_obj, mod.__dict__)` so Python 3.9 `@dataclass` + `from __future__ import annotations` modules (`agy_profile_pool.QuotaVerdict`) resolve `sys.modules[cls.__module__]`, and rolls back `sys.modules[mod_name]` without mutating `_SIBLING_MOD_CACHE` on any `BaseException` (restricted strictly to stateless/disk-backed helpers `refresh_session`, `agy_profile_pool`, and `_process_safety`).
  - Add `_WATCHED_SIBLING_PATHS` and `compute_server_code_mtime() -> int` (`blake2b(digest_size=6)` positive 48-bit integer over `(resolved_path, st_mtime_ns, st_size)`), keeping `SERVER_STARTUP_MTIME: int = compute_server_code_mtime()` compatible with `/api/status` `server_code_mtime` and `_check_and_schedule_hot_reload` / `start_server_daemon`.

### 3. Shared-Contract Uncommitted-Hub Gate, `PENDING_RFCS`, Bounded Scan & Watermark-Pin Audit (`task_03`)

- **`skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`L53-L65`, `L565-L685`, `L930-L998`, `L1238-L1265`, `L1375-L1675`, `L2325-L2410`, `L2520-L2545`, `LCD-3`)**:
  - Extend `resolve_topology` (`L581-L605`) and `resolve_default_domain` (`L655-L685`) so Satellite container symlinks (`shared-contracts -> ../<Hub>/shared-contracts`) select `(target_dir / domain).resolve()` when `(target_dir / domain).is_dir()` (preserving existing domain symlinks `shared-contracts -> ../<Hub>/shared-contracts/<domain>` and `find_primary_repo_root` worktree fallback).
  - Add `--allow-uncommitted-hub` and `--fail-on-pinned-tests` to `ack`.
  - `inspect_hub_git_state(contract_dir: Path) -> dict[str, Any]` & `check_hub_commit_reproducibility(contract_dir: Path, dom_data: dict[str, Any], live_hashes: dict[str, str]) -> list[str]`: dereference `resolved_dir = contract_dir.resolve()` first, resolve `hub_toplevel = Path(git -C <resolved_dir> rev-parse --show-toplevel).resolve()`, and compute `repo_rel_path = (resolved_dir / fn).resolve().relative_to(hub_toplevel).as_posix()`. In `cmd_ack`, bind `file_hashes`, `current_snapshot_id`, and `parse_*` semantic snapshots to one immutable byte map (`committed_bytes[fn]` from `git -C <hub_toplevel> show <head_sha>:<repo_rel_path>` verified byte-equal to working-tree `(resolved_dir / fn).read_bytes()`), failing closed (`exit 1`, `ERROR: UNCOMMITTED_HUB_CONTRACTS`) when dirty, unborn, or interleaved unless `--allow-uncommitted-hub` (which reads single-pass `disk_bytes` and sets `hub_commit_sha = "uncommitted"`), and emit `WARNING: UNREPRODUCIBLE_HUB_PROOF` (stderr + JSON `"warnings": [...]`) in `cmd_check` and `cmd_diff_check` when `git -C <hub_toplevel> show <recorded_sha>:<repo_rel_path>` mismatches `dom_data["file_hashes"]`.
  - `evaluate_domain_sync`: separate `has_contract_drift` from `has_pending_rfcs`, emitting `sync_status` in `{"IN_SYNC", "PENDING_RFCS", "DRIFT_DETECTED"}`, `"files_in_sync": not has_contract_drift`, `"pending_rfc_count": len(pending_rfcs)`, and `--strict` `"strict_failure_reason"` (`"contract_drift"` vs `"pending_rfcs"`, keeping `--strict` exit `1` on either).
  - `_iter_scannable_source_files(repo_root: Path)` & `scan_target_codebase`: expand `EXCLUDED_DIRS`, cap `MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024`, enumerate via `git -C <repo_root> ls-files -z --cached --others --exclude-standard` (`timeout=10`, bounded `os.walk` fallback outside git), and short-circuit losslessly once all target `endpoints`, `headers`, and `payload_keys` are found.
  - `detect_watermark_pinning_tests(...)`: filter synthetic 40-hex fixtures (`_is_synthetic_hex_sha`) and isolated `tmp_path`/`TemporaryDirectory` mock schema tests, classify live replaced `prev_hub_sha`/`prev_snapshot_id` or `.agents/contract_sync.json` pins as `confidence="high"` and unbound heuristic allow-lists as `confidence="advisory"`, warn on `stderr`, and exit `1` under `--fail-on-pinned-tests` strictly on `confidence="high"`. Amend `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`L1026`) with `self._commit_all(self.repo_root, "Hub satellite sync")` in `test_cdg_ec_05`, and test `#2437` `unknown -> concrete` parity.

### 4. Polyglot Impact Analysis, `diff-check` Routing & Workspace Manifest Parity (`task_04`)

- **`skills/impact-analysis/resources/scripts/check_code_impact.py` (`L62-L75`, `L131-L165`, `L245-L298`, `L355-L392`, `L465-L588`, Guardrail #2)**:
  - Preserve `find_paired_test(root: Path, src_file: Path) -> Path | None` signature consumed dynamically by `skills/dev-implementation/resources/scripts/design_risks.py:565-578`.
  - Expand `check_downstream_callers` extensions with `(".rs", ".astro", ".tsx", ".jsx", ".mjs", ".cjs")` and `ignored_dirs` with `{"target", ".venv", "venv", ".astro", ".next", "__pycache__"}`.
  - Extend `find_paired_test` with `_COMPATIBLE_TEST_EXTS`, co-located `<stem>.test<ext>` / `<stem>.spec<ext>` / `__tests__/<stem>.*`, parent/crate stem derivation for `{"lib", "mod", "index", "__init__", "main"}`, short stems `len(s) >= 2` where `2 <= len(s) <= 3` checks conventional test filenames (`test_<s>.*`, `<s>_test.*`, `<s>.test.*`, `<s>.spec.*`) first and restricts in-file content fallback strictly to module/import lines (`use `, `mod `, `import `, `from `, `require(`) (Guardrail #2), and inline Rust `#[cfg(test)]` fallback.
  - Set `"coverage_state": "NO_PAIRED_TEST_NO_REPORT"` (keeping `"coverage_percent": 0.0`) when `parsed_cov is None and test_file is None`, rendering `Unknown Coverage — No Paired/Nested Test Found, No Coverage Report` vs `0.0% Measured Coverage`.
  - Add `contract_gate_tests: list[str]` (`_is_contract_diff_check_test` + standalone symbol-independent `discover_contract_gate_tests(root)` scanning repository test suites even when `symbols` is empty or the gate suite imports no modified DTO, rendering `[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]`) and `manifest_parity_tests: list[str]` (`MANIFEST_FILENAMES = {"pubspec.yaml", "Cargo.toml", "package.json", "pnpm-workspace.yaml"}` + `discover_manifest_parity_tests`).

### 5. Section `"56"` Verification Registration & Tier C End-to-End Acceptance (`task_05`)

- **`scripts/verify.sh` (`L760-L768`) & `tests/test_asdl_e2e_acceptance_integration.py`**:
  - Register all five `tests/test_asdl_*_integration.py` suites under Section `"56"` (`# 56. Account Safety, Document Linter, Quota Hot-Reload, Shared Contracts, and Impact Analysis suites`), marking `tests/test_asdl_e2e_acceptance_integration.py` smoke-eligible (`True`), and run cross-subsystem Tier C acceptance (accepting both pre-merge `observation-log/` `status: open` and post-merge `observation-log/archive/` `status: actioned` states while verifying `obs-close` preservation on isolated `tmp_path` fixtures) plus `check_document.py` and `verify.sh --static-only` verification.

## Least-Confident Decisions

### LCD-1: Non-interactive macOS Keychain unlock-before-secret-read contract and executable-only Antigravity binary allowlist

- **Assumption**: Checking unencrypted Keychain item attributes (`security find-generic-password -s gemini <kc_path>` without `-w`/`-g`) and requiring `security unlock-keychain -p <kc_pass> <kc_path>` to return `0` unconditionally before any `-w` secret lookup avoids `SecKeychainCopySettings` (`show-keychain-info`) false-unlocked positives and prevents `SecurityAgent` GUI dialogs, while matching only the extracted executable token (`_extract_executable_and_args`) against `ANTIGRAVITY_APP_BUNDLE_MARKERS` and `_ANTIGRAVITY_TRUSTED_EXE_RE` fences every genuine Antigravity runtime process without matching non-Antigravity commands whose arguments touch `.gemini/antigravity/`.
- **If wrong**: Either a custom-password profile keychain lacking a jetski OAuth cache returns `None` (falling back to `state.vscdb` `antigravity.authSync` / `authStateWithContextSentinelKey` parity), or an unquoted wrapper binary path outside `.app/Contents/` and `/.gemini/` could be skipped by `--fix`. `task_01` tests locked keychains where `show-keychain-info` exits `0` while `unlock-keychain -p` exits `1` (asserting `0` `-w` secret calls), plus negative argument-injection probes for `python3` and `yaml-language-server` opening `.gemini/antigravity/` paths (`tests/test_asdl_account_block_and_companion_integration.py`).
- **Tasks**: `task_01_account_block_safety_and_visual_companion.md`

### LCD-2: Git-index mtime/size-keyed O(1) tracked-link cache and bytecode-fresh transactional sibling-module hot-reload

- **Assumption**: Keying `_TRACKED_INDEX_CACHE` by `(resolved_root, idx_mtime_ns, idx_size)` resolved via `git rev-parse --git-path index` invalidates immediately whenever `git add` mutates the index across standard repos and linked `.git` file worktrees while keeping `git ls-files -z` invocations `O(1)` per batch, and compiling fresh `read_bytes()` source inside `_SIBLING_MOD_LOCK` with transactional `sys.modules[mod_name]` rollback bypasses stale 1-second `.pyc` caches while preserving Python 3.9 `@dataclass` + `from __future__ import annotations` resolution (`agy_profile_pool.QuotaVerdict`).
- **If wrong**: A sibling helper throwing an exception mid-exec after mutating external state could leak partial effects if it were stateful; `task_02` restricts `_load_sibling_module` strictly to stateless/disk-backed helpers (`refresh_session`, `agy_profile_pool`, `_process_safety`), rolls back `sys.modules[mod_name]` and preserves `_SIBLING_MOD_CACHE` on any `BaseException`, and tests Python 3.9 cold-loads of real `agy_profile_pool.py` plus same-second, same-byte-length edits with pre-existing `__pycache__/*.pyc` (`tests/test_asdl_check_document_and_quota_reload_integration.py`).
- **Tasks**: `task_02_doc_linter_hardening_and_quota_hot_reload.md`

### LCD-3: Satellite container/domain symlink topology, single-snapshot Hub commit binding, and tiered watermark-pin confidence

- **Assumption**: Selecting `(target_dir / domain).resolve()` when a Satellite `shared-contracts` symlink targets a multi-domain Hub container directory (while preserving direct domain symlinks and `find_primary_repo_root` worktree fallback) and binding `cmd_ack`'s `file_hashes` and parsed snapshots to single-read `git show <head_sha>:<repo_rel_path>` bytes verified equal to working-tree bytes eliminates both container `TopologyError` failures and interleaved-edit provenance drift, while separating `confidence="high"` from `confidence="advisory"` watermark pins avoids false `--fail-on-pinned-tests` exits on synthetic fixtures.
- **If wrong**: An unmounted symlink or mid-`ack` Hub edit could abort `ack` before `.agents/contract_sync.json` is written; `task_03` fails closed (`exit 1`) without corrupting existing watermarks and tests container symlinks, domain symlinks, nested worktrees, and interleaved Hub modifications (`tests/test_asdl_sync_contracts_integration.py`).
- **Tasks**: `task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit.md`

## Impact Analysis

### Semantic Touchpoint Matrix

| Capability | Target Module & Anchor | Owner Task | `Blocked by` | Existing Callers / Suites to Keep Green |
|---|---|---|---|---|
| `.db`/`.pb` trajectory scan, `> 0` foreign report gate, headless Keychain `signedOut` sentinel parity, narrow Antigravity binary allowlist & `ANTIGRAVITY_AGENT` Visual Companion lifecycle (`Obs 2061, 2062, 0051, 0040, 2316, 2425`) | `skills/audit-account-block/resources/scripts/audit_account_block.py` (`L125-L160`, `L241-L255`, `L304-L317`, `L408-L483`, `L529-L535`, `L740-L862`, `L1060-L1070`), `skills/audit-account-block/references/profile-isolation-and-remediation.md` (`L54-L75`, `L160-L166`), `skills/dev-brainstorming/scripts/start-server.sh` (`L62-L75`, `L105-L120`), `skills/dev-brainstorming/visual-companion.md` (`L50-L70`) | `task_01` | None (Wave 1) | `skills/audit-account-block/resources/scripts/test_audit_account_block.py`, `scripts/remediate_profiles.py` |
| CommonMark `_iter_fence_states`, `^###\s+Task\s+\d+\b`, `stateDiagram-v2` transition lint, `file:///` resolution, git-index-keyed `--check-tracked-links` & `agy_quota.py` sibling hot-reload (`Obs 0047, 2032, 2175, 2364, 2397, 2034`) | `skills/doc_quality_check/resources/scripts/check_document.py` (`L46-L212`, `L263-L273`, `L350-L395`), `scripts/agy_quota.py` (`L41-L45`, `L67-L89`, `L4490-L4508`, `L5583-L5596`, `L6245-L6262`, `L6335-L6345`) | `task_02` | None (Wave 1) | `skills/doc_quality_check/resources/scripts/test_check_document.py`, `tests/test_dtrp_spec_sections_integration.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_rsdh_quota_modal_stack.py` |
| Satellite container/domain symlink topology, single-snapshot uncommitted-Hub `ack` gate & reproducibility warnings, `PENDING_RFCS` split, `git ls-files -z` `2 MiB` scan, tiered watermark-pin scan, `test_sync_contracts.py` 1-line `(amend)` & `#2437` parity (`Obs 2211, 2224, 2358, 2075, 2437`) | `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`L53-L65`, `L565-L685`, `L930-L998`, `L1238-L1265`, `L1375-L1675`, `L2325-L2410`, `L2520-L2545`), `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`L1020-L1035`) | `task_03` | `task_01` (Wave 2) | `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, `tests/test_ohk_cmr_and_contracts.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_phase3_watchdog_se12_and_c7.py` |
| Polyglot `.rs`/`.astro`/`.tsx`/`.jsx` callers, cross-extension & import-scoped short-stem (`2–3` char) pairing, `NO_PAIRED_TEST_NO_REPORT`, `contract_gate_tests` & `manifest_parity_tests` (`Obs 0037, 2322, 2323`) | `skills/impact-analysis/resources/scripts/check_code_impact.py` (`L62-L75`, `L131-L165`, `L245-L298`, `L355-L392`, `L465-L588`) | `task_04` | `task_02` (Wave 2) | `skills/impact-analysis/resources/scripts/test_check_code_impact.py`, `tests/test_dtrp_design_risks_unit.py`, `tests/test_dtrp_readiness_r9_integration.py` |
| `scripts/verify.sh` Section `"56"` registration, doc lint assertions & cross-subsystem Tier C acceptance | `scripts/verify.sh` (`L760-L768`), `tests/test_asdl_e2e_acceptance_integration.py` | `task_05` | `task_01`, `task_02`, `task_03`, `task_04` (Wave 3) | `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` |

Charter and pinned-literal check (`Check 1`): `scripts/verify.sh` (`task_05`) is in `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` (`task_01`) is in `behaviour_doc_paths`; all five tasks carry `review_tier: "full"`. Exactly one pre-existing test file carries `(amend)` (`skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` in `task_03`), giving **0 overlapping `Allowed files` across all 5 tasks**.

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory or symlink, and all CLI flags (`check_document.py --check-tracked-links`, `sync_contracts.py ack --allow-uncommitted-hub` and `--fail-on-pinned-tests`) and JSON keys (`files_in_sync`, `pending_rfc_count`, `strict_failure_reason`, `warnings`, `coverage_state`, `contract_gate_tests`, `manifest_parity_tests`) are additive backward-compatible internal kit extensions.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/account-safety-doc-linter-and-shared-contracts.xml tests/test_asdl_account_block_and_companion_integration.py tests/test_asdl_check_document_and_quota_reload_integration.py tests/test_asdl_sync_contracts_integration.py tests/test_asdl_check_code_impact_integration.py tests/test_asdl_e2e_acceptance_integration.py -> build/test-results/account-safety-doc-linter-and-shared-contracts.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| `.db`/`.pb` SQLite/protobuf profile audit, headless Keychain CLI boundary, process allowlist & `start-server.sh` env handoff | `audit_account_block.py`, `start-server.sh` | `remediate_profiles.py`, `server.cjs` env contract, multi-profile operators | Tier C1 real SQLite `state.vscdb` / `conversation_summaries.db` + `.pb` fixtures, `security`/`ps` process-boundary stubs & real bash `start-server.sh` launches |
| CommonMark Markdown/Mermaid AST/line lint, git index `(st_mtime_ns, st_size)` cache & `RLock` sibling `importlib` reload | `check_document.py`, `scripts/agy_quota.py` | `@doc_quality_check`, `QuotaDashboardHandler`, `/api/status` | Tier C1 real git worktrees (including symlinked paths + `git add` staging transitions) & multi-threaded sibling `.py` rewrite/reload harnesses |
| Hub/Satellite symlink git plumbing (`rev-parse`, `status`, `show`, `ls-files -z`) & atomic `.agents/contract_sync.json` watermark | `sync_contracts.py` | Satellite/Hub repos, `@quality_check` `diff-check` | Tier C1 dual-repo Hub + symlinked Satellite git fixtures, `.gitignore`d `.venv`/`data` trees & SHA-pinning test suites |
| Polyglot source/test/manifest filesystem graph & `ImpactReport` JSON/Markdown contract | `check_code_impact.py` | `design_risks.py` (`R9` pairing), `@impact-analysis` | Tier C1 polyglot `.rs`/`.astro`/`.tsx`/`pubspec.yaml`/`Cargo.toml` git repositories & LCOV/JSON report fixtures |
| Section `"56"` `SUITES` registry & cross-subsystem CLI workflow | `scripts/verify.sh`, all 6 subsystems | `@python-quality-check`, `scripts/verify.sh` | Tier C1 cross-subsystem end-to-end git workflow + `verify.sh --static-only` |

## Verification Environment

- **Data Isolation**: Every test builds isolated `antigravity_homes/<profile>` SQLite/protobuf directories, temporary Hub and symlinked Satellite git repositories, polyglot workspace trees, and stub `node`/`security`/`ps` shims strictly inside pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`.
- **Zero External Network, Zero GUI Modals, and Zero Live Daemon Mutations**: All five tasks exercise local Python 3 stdlib and POSIX bash code with zero outbound network calls (socket/network loaders are unused; tests bind or stub process boundaries locally) and zero calls to `security unlock-keychain` without `-p` or `find-generic-password` against real `<REAL_HOME>/antigravity_homes/` keychains.
- **Forbidden Live Stores**: This checkout's live `.devtool/state/`, `.devtool/GATE_LEDGER.md`, `.worktrees/`, `.vscode/settings.json`, `skills/check-quota/resources/dashboard/quota_dashboard.html`, `<REAL_HOME>/.d3nexus/`, and `<REAL_HOME>/antigravity_homes/`. Read-only assertions on tracked kit files (`skills/**/*.md`, `scripts/verify.sh`, `skill-observations/observation-log/*.md`) are permitted. No task requires any external `Needs` environment variable.
- **Live-Store Sentinel (`#2442` Heartbeat Exclusion)**: `task_01` (`tests/test_asdl_account_block_and_companion_integration.py::test_asdl_hp_01_pb_conversations_preserved_and_zero_foreign_suppressed`) snapshots the checkout's `.devtool/state/` before and after execution while explicitly excluding `quality_active.json`, `.quality_active.lock`, `*.lock`, and `*.tmp`.

## Comprehensive BDD Scenario Coverage

All 25 scenarios (`ASDL-HP-01`..`ASDL-HP-05`, `ASDL-EC-01`..`ASDL-EC-05`, `ASDL-ST-01`..`ASDL-ST-05`, `ASDL-AR-01`..`ASDL-AR-05`, `ASDL-FR-01`..`ASDL-FR-05`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Three-Wave Conflict-Free Execution DAG (`0` Overlapping `Allowed files` Across All 5 Tasks)**:
  - **Wave 1 (Parallel across 2 file-disjoint tasks)**: `task_01` (`audit_account_block.py`, `profile-isolation-and-remediation.md`, `start-server.sh`, `visual-companion.md`) and `task_02` (`check_document.py`, `scripts/agy_quota.py`).
  - **Wave 2 (Parallel across 2 file-disjoint tasks)**: `task_03` (`sync_contracts.py`, `test_sync_contracts.py` `(amend)` — blocked by `task_01`) and `task_04` (`check_code_impact.py` — blocked by `task_02`).
  - **Wave 3 (Final Convergence & Section `"56"` Wiring)**: `task_05` (`scripts/verify.sh` Section `"56"` and `tests/test_asdl_e2e_acceptance_integration.py` — blocked by `task_01`, `task_02`, `task_03`, and `task_04`).
- **Concurrent Sibling Epic Tail-Rebase Sequencing (`scripts/verify.sh`)**: Appending Section `"56"` to `SUITES` in `scripts/verify.sh` shares the tail insertion point with concurrent Sub-Epic C1b (Section `"54"`) and Wave C2b (Section `"55"`). At Stage 4 branch integration onto `main`, preserve strict numeric tail ordering `"53" -> "54" -> "55" -> "56"`.
- **Rebase-Safe Post-Merge Observation Closure (Stage 4 / Gate 5)**: Upon Stage 4 local merge into `main`, close all `20` observations (`0037, 0040, 0047, 0051, 2032, 2034, 2061, 2062, 2075, 2175, 2211, 2224, 2316, 2322, 2323, 2358, 2364, 2397, 2425`, plus `2437` citing `5766aff2`) via `./bin/d3nexus obs-close` so recorded commit SHAs are immutable post-merge `main` SHAs.
- **Rollback Plan**: All changes are stdlib-only and backward-compatible; reverting the epic merge commit restores prior script behavior cleanly with zero state migration.

## Kanban Tasks Breakdown

1. [Task 01](task_01_account_block_safety_and_visual_companion.md) — Preserve native `.pb` conversation ownership in `audit_account_block.py`, gate `"<N> foreign trajectories"` on `stale_conversation_count > 0`, disambiguate `authStateWithContextSentinelKey` (`signedOut`) via headless metadata-check + unconditional `unlock-keychain -p` primary-email resolution, enforce executable-only Antigravity binary allowlist validation (`_extract_executable_and_args`), and harden `start-server.sh` + `visual-companion.md` for `ANTIGRAVITY_AGENT` auto-foregrounding and empty `BRAINSTORM_OWNER_PID` handling (`Obs 2061, 2062, 0051, 0040, 2316, 2425`) (`ASDL-HP-01`, `ASDL-EC-01`, `ASDL-ST-01`, `ASDL-AR-01`, `ASDL-FR-01`; `LCD-1`; `review_tier: "full"`).
2. [Task 02](task_02_doc_linter_hardening_and_quota_hot_reload.md) — Unify CommonMark `_iter_fence_states` across `check_document.py`, narrow plan-task ToC checks to `^###\s+Task\s+\d+\b`, add `stateDiagram-v2` transition lexer linting (skipping `state "..." as <id>` declarations), resolve `file:///` URIs, add git-index `(st_mtime_ns, st_size)`-keyed `O(1)` `--check-tracked-links`, and add bytecode-fresh transactional `_load_sibling_module` + composite `compute_server_code_mtime()` to `scripts/agy_quota.py` (`Obs 0047, 2032, 2175, 2364, 2397, 2034`) (`ASDL-HP-02`, `ASDL-EC-02`, `ASDL-ST-02`, `ASDL-AR-02`, `ASDL-FR-02`; `LCD-2`; `review_tier: "full"`).
3. [Task 03](task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit.md) — Support Satellite container and domain `shared-contracts` symlinks in `resolve_topology`/`resolve_default_domain`, bind `cmd_ack` hashes and parsed snapshots to single-read committed Hub bytes (`--allow-uncommitted-hub` override) with `git show <sha>:<repo_rel_path>` reproducibility warnings in `check`/`diff-check`, split `PENDING_RFCS` from `DRIFT_DETECTED`, accelerate `scan_target_codebase` via `git ls-files -z` + `2 MiB` cap + lossless early exit, add tiered `detect_watermark_pinning_tests` (`--fail-on-pinned-tests` strictly on `confidence="high"`), amend `test_sync_contracts.py` `L1026`, and verify `#2437` `unknown -> concrete` parity (`Obs 2211, 2224, 2358, 2075, 2437`) (`ASDL-HP-03`, `ASDL-EC-03`, `ASDL-ST-03`, `ASDL-AR-03`, `ASDL-FR-03`; `LCD-3`; `review_tier: "full"`).
4. [Task 04](task_04_polyglot_impact_diff_check_and_manifest_parity.md) — Extend `check_code_impact.py` with `.rs`/`.astro`/`.tsx`/`.jsx`/`.mjs`/`.cjs` caller scanning, cross-extension + crate/module + inline Rust `#[cfg(test)]` + filename-first/import-scoped short-stem (`2 <= len(s) <= 3`) test discovery, `NO_PAIRED_TEST_NO_REPORT` vs measured `0.0%` coverage states, symbol-independent `discover_contract_gate_tests` (`contract_gate_tests`) for `sync_contracts.py diff-check` suites, and `manifest_parity_tests` discovery for workspace manifests (`Obs 0037, 2322, 2323`) (`ASDL-HP-04`, `ASDL-EC-04`, `ASDL-ST-04`, `ASDL-AR-04`, `ASDL-FR-04`; `review_tier: "full"`).
5. [Task 05](task_05_verify_section56_and_e2e_acceptance.md) — Register all five `tests/test_asdl_*_integration.py` suites under Section `"56"` in `scripts/verify.sh` and implement end-to-end cross-subsystem Tier C acceptance (`tests/test_asdl_e2e_acceptance_integration.py`) covering all `20` observation contracts across pre- and post-`obs-close` states, doc lint cleanliness, and static verification (`ASDL-HP-05`, `ASDL-EC-05`, `ASDL-ST-05`, `ASDL-AR-05`, `ASDL-FR-05`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Component Design §§3.5 & 6.1**: Gate 1 implementation coding guardrails (non-AC-changing). Per Role 1.0's Gate 1 approval instructions: (1) `_TRACKED_INDEX_CACHE` in `check_document.py` (`task_02`) keys on `(resolved_root, idx_mtime_ns, idx_size)` where the git index path is resolved via `git -C <resolved_root> rev-parse --git-path index` so in-process `pytest` runs executing `git add` between `check_file(..., check_tracked_links=True)` calls observe newly staged files immediately while preserving `O(1)` `git ls-files -z` batching; and (2) `find_paired_test` in `check_code_impact.py` (`task_04`) matches conventional test filenames (`test_<s>.*`, `<s>_test.*`, `<s>.test.*`, `<s>.spec.*`) first for short `2 <= len(s) <= 3` stems (`db.rs`, `ui.ts`, `io.rs`) and restricts in-file content matching for `len(s) <= 3` strictly to module/import lines (`use `, `mod `, `import `, `from `, `require(`) rather than bare `\b<s>\b` local-variable occurrences.
- **[SE-02] Principal Review Round 1 Hardening (§§1.3, 1.4, 4.1, 5.1, 6.2 & Verification Strategy)**: (1) `is_antigravity_profile_process` validates the extracted executable token (`_extract_executable_and_args`) rather than whole-command substrings so argument paths under `.gemini/antigravity/` never authorize `SIGKILL`; (2) `_resolve_profile_primary_email` checks unencrypted item attributes without `-w`/`-g` and runs `unlock-keychain -p` unconditionally rather than relying on `show-keychain-info`; (3) `agy_quota._load_sibling_module` compiles fresh `read_bytes()` source (bypassing stale 1s `.pyc` caches) with transactional `sys.modules` rollback for Python 3.9 `@dataclass` + postponed annotations; (4) `sync_contracts.resolve_topology` and `resolve_default_domain` support Satellite container symlinks (`<resolved_target>/<domain>`) alongside domain symlinks, and `cmd_ack` binds hashes and parsed snapshots to single-read committed Hub bytes; (5) `check_code_impact.discover_contract_gate_tests` scans test files independently of `symbols` and `find_paired_test`; and (6) `ASDL-ST-05` in `test_asdl_e2e_acceptance_integration.py` accepts both pre-merge `observation-log/` (`status: open`) and post-merge `observation-log/archive/` (`status: actioned`) states while testing `obs-close` preservation on isolated `tmp_path` fixtures.

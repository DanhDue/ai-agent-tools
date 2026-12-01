# Release Notes: d3nexus v1.37.0

**Release Date:** November 30, 2026  
**Version:** `1.37.0`  
**Git Tag:** `v1.37.0`, `d3nexus--v1.37.0`

---

## Executive Summary

`v1.37.0` delivers **APFS Worktree Storage Optimization**, **Cross-Stack Rust/Flutter/Python Build Cache & Mtime Mirroring**, **Receipt-Backed Gate 4 Fast-Path & Host Heavy-Capability Semaphore**, **Tasks Dashboard Pool Management, Quota Sync & Chosen-Profile Persona Selector**, and **Dispatch & Observation Anchoring Hardening** across Antigravity, Claude Code, Codex, and Kiro CLI.

---

## Gate 4 throughput

- **Fail-fast**: in profiles `pr` and `epic`, a provider skips its next heavy capability and every later one after a failure (`BLOCKED`, blocker code `skipped_after_failure`); `--no-fail-fast` restores the full run.
- **Capability cache**: the optional top-level `capability_cache` manifest key (`closure`, `artifacts`, `key_commands`) reuses an earlier PASS while the tracked closure is unchanged; the six `*-quality.schema.json` files and the validators accept it. Repository-local validators must update their manifest key whitelist to accept `capability_cache` before a manifest declares it. See `skills/quality_check/references/gate4-speed-guide.md`.
- **Pre-Review Gate order**: a passing `quality_check` profile `pr` run (the Pre-Review Gate) precedes `/cross-model-review`, and Gate 4 (profile `epic`) runs once on the converged SHA.
- **`verify.sh` flags**: `--static-only` runs the static sections only; `--suites-only [--full] [--quiet]` runs the suite scheduler only, so the kit manifest runs every suite once per Gate 4.

---

## Lifecycle token economy

Epic `lifecycle_token_economy`: measure what an epic costs in tokens and cut the fixed overhead of every session. Usage is in section 9 of `skills/dev-lifecycle/references/governance-checklists.md`.

- **Token report**: `d3nexus token-report --epic <slug>` (`scripts/token_report.py`) writes `.devtool/epic/<slug>/token_report.json` with calls, cached and uncached input, mean and peak context by role and persona. Every pool dispatch that names an epic appends a line to `.devtool/logs/dispatch_<slug>.jsonl`.
- **Compact `resume_context.py`**: the default output is the compact summary, at most 4096 bytes; `--full` prints the previous complete harvest. The state-writing modes (`--state`, `--gate`, `--checkpoint`, `--pending-decision`, `--clear-decision`) print one line.
- **`headless_flags`**: the new `personas.default.json` key appends `--strict-mcp-config --tools Bash,Read,Edit,Write,Glob,Grep,Skill` to headless Claude commands, and dispatch sets `D3NEXUS_HEADLESS=1` so the session-start hook stays silent. Measured first-call context (Claude Code 2.1.311, `claude-sonnet-5-5`, 2026-12-01): 48,166 tokens before, 28,722 with the shipped flags. An empty list restores the previous command; `scripts/measure_headless_baseline.py --out <file>` re-measures on your host.
- **Slimmed skills**: `skills/task-observer/SKILL.md` (31,799 to 5,295 bytes) and `skills/subagent-driven-development/SKILL.md` (38,538 to 19,663 bytes) keep a stub and a link per section; the moved text lives in each skill's `references/`.
- **Not in this release**: the runner-first AUTO MODE. `lifecycle_runner.py` is unchanged and moves to a follow-up epic; `rules/CRITICAL_RULES.md` and the two lifecycle skills are not edited.

---

## Key Highlights

### 1. APFS Worktree Storage & Cross-Stack Build Cache Optimization (`scripts/_worktree_storage.py`, `scripts/worktree_gc.py`, `bin/d3nexus`)
- **APFS Copy-on-Write Engine & Garbage Collection**: Adds `bootstrap-seed`, writer locks, disk-space guardrails, import-isolated `sitecustomize.py` execution (`exec`), `pool_mounts` (`cow_copy` / `symlink`) parity, and `d3nexus worktree-gc` with bridge-symlink protection.
- **Rust, Flutter & Python Cache Seeding**: Mirrors base-checkout mtimes onto content-identical Rust worktree files, adds `warm-base` (Rust & Dart `codegen`), CoW-clones pool `.venv`s, seeds `.mypy_cache`, shares toolchain/ML caches across profiles under `$REAL_HOME`, and gates `cargo`, `pytest`, and `mypy` on host heavy slots.

### 2. Gate 4 Fast-Path, Host Semaphore & Dispatch Hardening (`skills/quality_check/`, `scripts/`)
- **Host Heavy-Capability Semaphore & Receipt Fast-Path**: Adds cross-repo `fcntl.flock` serialization (`_host_heavy_semaphore.py`, default `K=2`), wave `max()` estimation in `estimate_heartbeat.py`, and `build/quality/gate4_receipt.json` certification (`--mark-gate4-complete`) with `< 2s` metadata-only rebinding (`--rebind-if-code-unchanged`).
- **Checkout & Observation Guards**: Fast-fails concurrent write-mode `dev_config.py dispatch` (`slot_busy`), shares bookkeeping clean-tree exemptions (`_bookkeeping_paths.py`), skips ephemeral slot `window.title` edits, restores `before_vscode_settings`, skips date-named files in `task-observer` ID allocation, and sets `D3NEXUS_OBS_DIR` in `hooks/session-start`.

### 3. Tasks Dashboard Pool CRUD, Quota Sync & Persona Model Selector (`skills/check-tasks/`, `skills/check-quota/`, `scripts/model_discovery.py`)
- **Agy Profile Pool CRUD**: Adds `/api/agy-pool/discover`, `/api/agy-pool/add`, `/api/agy-pool/remove`, top-right `+ Add Profile` modal, and `500ms` `user-select: none` long-click profile removal preserving the 7-column table layout.
- **Bidirectional Quota Sync**: Synchronizes refreshed Check Quota payloads into `agy_profile_leases.json` (`sync_cached_quota`), invalidates `TasksServer` warmup caches on `mtime_ns`/`size` changes, adds `Pool Profiles` quick filtering, and fires `postMessage({ action: "quota_refreshed" })`.
- **Chosen-Profile Model Discovery & Bindings**: Adds `scripts/model_discovery.py` and `/api/personas/models`, `/api/personas/models/rescan`, and `/api/personas/binding` for single chosen-profile `agy` + dynamic-regex `claude` + `codex` scanning, auto-registration, stale-response guards, and compact inline `Persona Bindings` selectors.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **137 test suites PASS** in `91.11s` (`PASS — safe to publish`).
- `@quality_check` (`profile: epic` on `1d07b7c5`): **`GATE_VERDICT: PASS`** (`format` 124 files formatted, `lint` All checks passed, `type_check` 7 files clean, `test` `1625 passed, 24 subtests passed`, `architecture` `PASS — safe to publish`).

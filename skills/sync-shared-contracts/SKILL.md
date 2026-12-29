---
name: sync-shared-contracts
description: Audits shared contract deltas (check), generates requirements briefs with snapshot watermarks (brief), and records scope-bound acknowledgements (ack) across Satellite and Hub repositories with dev-lifecycle integration.
---

# Sync Shared Contracts

## Overview

The `sync-shared-contracts` skill automates Day-2 continuous synchronization for multi-repository ecosystems initialized with `d3nexus:setup-shared-contracts`.

While `setup-shared-contracts` handles Day-0 topology initialization, `sync-shared-contracts` provides a zero-dependency standard-library Python engine (`sync_contracts.py`) to continuously audit contract deltas, evaluate target codebase readiness, generate structured Contract Requirements Briefs, and orchestrate target repository feature work through `d3nexus:dev-lifecycle`.

## When to Use

- When auditing contract drift between a central Hub control plane and Satellite repositories (worker nodes, web apps, or mobile clients).
- When generating an actionable Contract Requirements Brief (`brief`) with a composite `snapshot_id` to feed into `d3nexus:dev-lifecycle`.
- When running Stage 3 (`dev-implementation`) inside nested git worktrees (`.worktrees/<epic_dir>`) where relative symlinks must resolve cleanly against the primary checkout root.
- When acknowledging contract updates (`ack`) with snapshot-bound guards, selective RFC scope tracking, and semantic baseline persistence in `.agents/contract_sync.json`.

## 3-Layer Hybrid Delta Engine

The CLI engine evaluates synchronization state across three complementary layers:

1. **Layer 1: Git History, SHA-256 Watermark, and Normalized Baseline Diff**:
   - Computes individual SHA-256 hashes for the three canonical files (`api_contract.md`, `architecture_and_flow.md`, `gaps_and_rfcs.md`) and a composite `snapshot_id`.
   - Persists a normalized `baseline_snapshot` in `.agents/contract_sync.json` (including dotted `payload_fields` type mappings such as `metrics.execution_time_ms: integer` and `rfcs` metadata) to enable semantic diffing even without Git history or with uncommitted edits.
2. **Layer 2: Dual-Format Structured Markdown Parser**:
   - Parses both `setup-shared-contracts` Markdown tables and live narrative contracts (HTML comment metadata `Version: X.Y.Z`, `### Title (METHOD /path)` headings, and bullet pairs `* **Method**: ...` / `* **Path**: ...`).
   - Normalizes RFC and Gap statuses from `gaps_and_rfcs.md` into `ACTIONABLE_PENDING` (`OPEN`, `PROPOSED`, `DRAFT`, `IN_REVIEW`), `ACKNOWLEDGED_ACTIVE` (`ACCEPTED`, `APPROVED`, `IMPLEMENTED`), and `INACTIVE` (`SUPERSEDED`, `REJECTED`).
   - Rejects unparseable contracts or files with zero recognizable endpoints with exit code `1` (`UNSUPPORTED_CONTRACT_FORMAT`).
3. **Layer 3: Target Codebase Heuristic Scanner**:
   - Recursively walks target source code (skipping `.git`, `.worktrees`, `shared-contracts`, `.devtool`, `.agents`, and build artifacts).
   - Matches parameterized endpoints (e.g., `/api/v1/lyrics-sync/tasks/{id}/progress` -> static route fragments `/api/v1/lyrics-sync/tasks` and `/progress`), authentication headers, and `snake_case` / `camelCase` DTO field keys (`lease_duration_ms` / `leaseDurationMs`) as `FOUND_IN_CODE` or `MISSING_IN_CODE`.

## Worktree-Aware Topology Resolution

In Satellite repositories, `shared-contracts` is a relative symbolic link pointing to a Hub domain (e.g., `../Hub/shared-contracts/<domain>`).

When Stage 3 (`dev-implementation`) tasks execute inside an isolated worktree at `.worktrees/<epic_dir>`, directory nesting shifts by two levels. `sync_contracts.py` automatically detects worktrees via `.git` metadata and resolves the relative symlink target against the primary repository root without modifying the tracked symlink. Codebase scanning and `.agents/contract_sync.json` writes remain strictly local to the worktree.

Symlink traversal is bounded to a maximum of 10 hops (`MAX_SYMLINK_HOPS = 10`) to prevent infinite recursion on circular links.

## 5-Step Orchestrated Bridge into dev-lifecycle

When bridging contract changes into target codebase implementation, follow this 5-step lifecycle workflow:

```mermaid
flowchart TD
    S1["1. Preflight Audit<br/>sync_contracts.py check & brief"]
    S2["2. Scope Confirmation<br/>Confirm snapshot_id & --rfc scope"]
    S3["3. Inception (Stage 1 & 2)<br/>dev-brainstorming & dev-designer"]
    S4["4. Implementation (Stage 3)<br/>Worktree TDD + sync_contracts.py ack"]
    S5["5. Finish (Stage 4)<br/>finishing-a-development-branch"]

    S1 --> S2 --> S3 --> S4 --> S5
```

### Step 1: Preflight Audit & Brief Generation
Run `sync_contracts.py check` and `sync_contracts.py brief --domain <domain>`.
- If `shared-contracts` is missing or dangling, run `d3nexus:setup-shared-contracts`.
- Before editing Hub `gaps_and_rfcs.md` or canonical contracts, check active sibling Stage-3 worktrees (`d3nexus check-tasks` / `.worktrees/`) so concurrent epics do not collide on `snapshot_id`, and inspect Hub DB migrations/constraints when shared tables are touched.
- In Satellite Mode, draft RFC proposals inside `.devtool/epic/<epic_dir>/` (never mutating the read-only `shared-contracts` symlink directly).
- If status is `IN_SYNC` and no `MISSING_IN_CODE` items remain, report synchronization is complete and stop.

### Step 2: Scope Confirmation
Present the generated **Contract Requirements Brief** to the developer:
- Record the target `snapshot_id`.
- Confirm the explicit implementation scope using `--rfc <ID1> [<ID2> ...]` (or repeated `--rfc <ID>`). **`--all-rfcs` is forbidden in lifecycle workflows** — never recommend or invoke `--all-rfcs` inside an epic because it over-acknowledges unrelated domain RFCs.

### Step 3: Inception (Stage 1 & Stage 2)
Enter `d3nexus:dev-lifecycle` using the brief as grounding context:
- **Unit 0 Contract-First Landing**: Land shared contracts, public interfaces, and DB migrations first on `develop` as a small **Unit 0**. Feature branches MUST NOT bump contract `Version:` headers outside Unit 0. Pass `--allow-on-base` to `sync_contracts.py ack` only for Unit 0 contract landings directly on the base branch; unflagged `ack` on a base branch exits `1` (`ERROR: BASE_BRANCH_ACK_REFUSED`).
- **Stage 1 (`dev-brainstorming`)**: Draft the English spec without re-opening settled wire contracts.
- **Stage 2 (`dev-designer`)**:
  - **Hub Mode**: Enforce `task_01` as the contract update task. At the end of `task_01`, run `sync_contracts.py brief` to record the refreshed `snapshot_id`. The final Hub task binds `ack --snapshot <refreshed_id>` to that refreshed snapshot.
  - **Satellite Mode**: Enforce `task_01` as consumer DTO/client update. The tracked symlink `shared-contracts` remains strictly read-only (never added to `Allowed files`). When the Hub producing epic is already `Done`, verify the live producer handler/DTO code against `api_contract.md` and `architecture_and_flow.md` (recording `Code-Verified Contract Facts` in the HLD/task) before freezing consumer fixtures.
  - **Both Modes (Two-Phase Ack)**: During parallel work, intermediate tasks run scoped `sync_contracts.py check --strict --rfc <ID1> [<ID2> ...] --ignore-unacked-out-of-scope` (never early `ack`). Assert only this epic's own RFC/GAP delta (never hardcoding unrelated global backlog counts), verify per-item code/test evidence before marking any `GAP`/`RFC` `IMPLEMENTED` or running `ack`. At the landing turn, perform a **single owner-approved scoped `ack`** (`--snapshot <id> --rfc <ID1> [<ID2> ...]`, with `.agents/contract_sync.json` in `Allowed files`; `--all-rfcs` is forbidden), read the contract delta diff, and regenerate any stale brief flagged by `WARNING: STALE_SNAPSHOT_REFERENCES:` (Obs `2629`), followed by `sync_contracts.py check --strict --rfc <ID1> [<ID2> ...]`.

### Step 4: Implementation (Stage 3)
Execute tasks inside an isolated worktree (`.worktrees/<epic_dir>`) through `d3nexus:dev-implementation`:
- Run TDD verification for each task.
- The final task executes `sync_contracts.py ack` and confirms strict check passes.
- Run the Pre-Review Gate (`audit_epic.py` + traceability + `@quality_check --profile epic`), transition automatically into `/cross-model-review` (no intermediate Review Choice prompt), pass Gate 4 on convergence (`--finalize-pre-review`, or a full run after a code change), and present the unified Gate 5 + Stage 4 Finish prompt.

### Step 5: Branch Finishing (Stage 4)
Invoke `d3nexus:finishing-a-development-branch` to merge the branch and archive epic artifacts.

## CLI Engine Reference

```bash
# Audit contract drift (exits 0 on IN_SYNC or informational, exits 1 on drift with --strict)
# --rfc accepts both multi-value (--rfc RFC-001 RFC-002) and repeatable (--rfc RFC-001 --rfc RFC-002) forms
python3 sync_contracts.py check [--repo-root <path>] [--domain <name>] [--json] [--strict] [--rfc <ID1> [<ID2> ...]] [--ignore-unacked-out-of-scope]

# Generate Contract Requirements Brief
python3 sync_contracts.py brief [--repo-root <path>] [--domain <name>] [--output <path>]

# Acknowledge watermark state and update baseline snapshot atomically (always scope with --rfc;
# pass --allow-on-base only for Unit 0 contract landings on the base branch; --all-rfcs is forbidden in lifecycle workflows)
python3 sync_contracts.py ack [--repo-root <path>] [--domain <name>] [--snapshot <id>] --rfc <ID1> [<ID2> ...] [--allow-on-base] [--fail-on-pinned-tests]

# Verify branch diff against shared contract mappings and waivers
python3 sync_contracts.py diff-check [--repo-root <path>] [--base-ref <ref>] [--domain <name>] [--allow-dirty] [--json]
```

After `ack`, a test that hardcodes a `sha256:` snapshot literal prints `WARNING: WATERMARK_PINNING_TESTS_DETECTED` on stderr. `--fail-on-pinned-tests` makes a high-confidence match exit `1`. Tracked files still referencing the replaced `snapshot_id` print `WARNING: STALE_SNAPSHOT_REFERENCES:` (Obs `2629`) so briefs are regenerated and diffs inspected at the landing turn. Unflagged `ack` on a base branch exits `1` (`ERROR: BASE_BRANCH_ACK_REFUSED`); pass `--allow-on-base` only for Unit 0. The rule behind snapshot literals is in `worker-execution-rules.md` (No Hardcoded Contract Snapshot Literals).

When acknowledging contracts or writing fake servers for journey tests, read [Fake Server Wire-Value Rejection](../dev-implementation/references/ui-and-test-lessons.md#fake-server-wire-value-rejection).

## Contract Diff Gate (diff-check)

The `diff-check` subcommand enforces contract governance during pull requests and Gate 4 quality checks:

1. **Gate Invariant**: Any source file change within a domain's mapped surface area (`.agents/contract_map.json`) must be accompanied by:
   - Hub Mode: A matching canonical contract change under `shared-contracts/<domain>/`.
   - Satellite Mode: A fresh watermark acknowledgment (`ack`) in `.agents/contract_sync.json` matching the live `snapshot_id`, or `pre_acknowledged_live_snapshot` (Obs `2533`: merge-base `.agents/contract_sync.json` already matches the live `snapshot_id`).
   - Both Modes: Or an active path-scoped waiver newly introduced in this diff.
2. **CLI Arguments & Options**:
   - `--repo-root <path>`: Path to repository root (defaults to current working directory).
   - `--base-ref <ref>`: Git reference for merge-base calculation (e.g. `main`, `develop`, `{base_ref}`). If omitted, falls back to the `base_ref` declared in `.agents/contract_map.json`, then trunk fallback (`develop`/`main`) when missing locally (Obs `2534`), failing closed `BLOCKED` if neither exists.
   - `--domain <name>`: Optional repeatable filter to verify only specific domains. Passing an unknown domain exits `2` (`BLOCKED`).
   - `--allow-dirty`: Permitted only for uncommitted `review_tier: "full"` Tier C task tests running inside worker slots; audits committed `merge_base..HEAD` while STILL returning `BLOCKED` (exit `2`) whenever `shared-contracts`, `.agents/contract_map.json`, or `.agents/contract_sync.json` (tracked or untracked) is dirty. Omit `--allow-dirty` at Gate 4 and release to preserve strict clean-tree enforcement.
   - `--json`: Emits machine-readable verification summary including per-domain `domains` proof records and `active_waivers`.
3. **Exit Code Mapping**:
   - `0` (`PASS`): All mapped file changes are accompanied by contract changes, fresh `ack`, or valid waivers (or no mapped files changed).
   - `1` (`FAIL`): Unacknowledged mapped file changes, outdated `ack`, or invalid/stale waivers.
   - `2` (`BLOCKED`): Dirty tracked working tree (or dirty protected contract path under `--allow-dirty`), missing/invalid `.agents/contract_map.json`, missing `shared-contracts/` directory or symlink, unresolved base ref, git command failure, or unknown `--domain` filter.
4. **Git Diffing & Baseline Probing**:
   - Diffing executes `git diff --no-ext-diff --no-renames --name-only -z <merge_base>..HEAD` to parse exact file paths with NUL delimiters, preserving whitespace and paths requiring C-quoting.
   - Baseline file presence is probed using `git ls-tree` at merge-base.
   - Baseline-union domain mapping merges domains from HEAD and merge-base maps; if a domain is new (bootstrap), empty-baseline rules apply cleanly.
5. **Satellite Domain Isolation**:
   - On Satellite repositories, `shared-contracts` is a symlink bound to a single domain. `diff-check` verifies that `contract_map.json` only configures that linked domain.
6. **Path-Scoped Waivers & RFC Status**:
   - Waivers must be newly introduced in the branch diff; historical waivers present at `merge-base` cannot mask new file changes.
   - Each waiver must set `gap: null` or reference a documented `GAP-XX` in `gaps_and_rfcs.md` with active/pending status (`ACTIONABLE_PENDING`).
7. **Gate 4 Quality Check Wiring**:
   - Configured in `.agents/quality/*-quality.json` across all six quality providers (always omitting `--allow-dirty` so Gate 4 enforces a clean working tree):
     `["python3", "{skills_dir}/sync-shared-contracts/resources/scripts/sync_contracts.py", "diff-check", "--base-ref", "{base_ref}"]`
   - Quality providers map exit code `2` to check status `BLOCKED` for `contract_diff`, while exit code `0` maps to `PASS` and `1` maps to `FAIL`.

## Contract Map Schema (.agents/contract_map.json)

```json
{
  "schema_version": 1,
  "base_ref": "develop",
  "domains": {
    "lyrics-sync": {
      "paths": [
        "src/models/lyrics/**",
        "src/adapters/lyrics/**"
      ],
      "exclude": [
        "src/models/lyrics/internal/**",
        "**/*.md"
      ]
    }
  },
  "waivers": [
    {
      "id": "W-2026-10-31-01",
      "domain": "lyrics-sync",
      "paths": ["src/models/lyrics/experimental/**"],
      "gap": "GAP-01",
      "reason": "Temporary experimental model pending upstream review"
    }
  ]
}
```

## Watermark Schema (.agents/contract_sync.json)

```json
{
  "schema_version": 1,
  "mode": "satellite",
  "domains": {
    "lyrics-sync": {
      "snapshot_id": "sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
      "hub_commit_sha": "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2",
      "contract_version": "1.1.0",
      "last_synced_at": "2026-10-30T18:30:00Z",
      "file_hashes": {
        "api_contract.md": "sha256:...",
        "architecture_and_flow.md": "sha256:...",
        "gaps_and_rfcs.md": "sha256:..."
      },
      "acknowledged_rfcs": ["RFC-001"],
      "pending_rfcs": [],
      "acknowledged_endpoints": [
        "POST /api/v1/lyrics-sync/tasks/claim",
        "GET /api/v1/lyrics-sync/status"
      ],
      "baseline_snapshot": {
        "endpoints": ["POST /api/v1/lyrics-sync/tasks/claim"],
        "headers": ["Authorization", "X-Worker-Token"],
        "payload_keys": ["task_id", "lease_duration_ms"],
        "payload_fields": {
          "task_id": "string",
          "lease_duration_ms": "integer"
        },
        "pipeline_steps": ["Lease Acquisition", "Input Validation"],
        "rfcs": {
          "RFC-001": {
            "status": "ACKNOWLEDGED_ACTIVE",
            "raw_status": "APPROVED",
            "title": "Initial Baseline"
          }
        }
      }
    }
  }
}
```

## Quick-Guide

- English Quick Guide: [docs/shared-contracts-quick-guide.en.md](../../docs/shared-contracts-quick-guide.en.md)
- Vietnamese Quick Guide: [docs/shared-contracts-quick-guide.vi.md](../../docs/shared-contracts-quick-guide.vi.md)



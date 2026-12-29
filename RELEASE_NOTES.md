# Release Notes: d3nexus v1.50.0

- **Release Date:** December 29, 2026
- **Version:** `1.50.0`
- **Git Tag:** `v1.50.0`, `d3nexus--v1.50.0`

---

## Executive Summary

`v1.50.0` prevents parallel epics on one repository and machine from colliding during verification and landing, while rolling up Batch 2 documentation hygiene, Batch 3 targeted reliability/exposure fixes, claim/evidence rules, negative-proof tactics, gate message truthfulness, and clean plugin installs.

Four changes need attention when you update:

1. **Heavy `epic` and `release` gates now serialize per machine with an automatic `10.0 GiB` / `20.0 GiB` disk floor.** When no other heavy step holds a slot, the default floor is `10.0 GiB` (`[single]`); when `other_heavy_steps()` sees another live heavy slot, it raises to `20.0 GiB` (`[concurrent beside: ...]`). Repositories needing a different floor can set `"gate_min_free_disk_gb"` (and optionally `"gate_min_free_memory_gb"`) in `.agents/quality/check_quality.json`; `ai-agent-tools` sets `5.0`.
2. **`integrate_branch.py land` enforces the repository landing queue and certified receipts.** A landing requires an active turn and a `gate4_receipt.json` with `base_mode: "branch"` and `landing_certified: true`; Pre-Review Gates may pin a base commit (`base_mode: "pinned"`).
3. **`sync_contracts.py ack` guards base-branch landings with `--allow-on-base`.** Unit 0 shared-contract acknowledgements on base branches pass `--allow-on-base` explicitly; `--all-rfcs` is removed from the brief template.
4. **`d3nexus check-exposure --staged` / `--base` fails on newly added host profile names (`E3`).** Unchanged baseline files remain warnings.

The full list of changes, with file names and flags, is the `1.50.0` entry of `CHANGELOG.md`.

---

## 1. What Changed

### 1.1 Multi-epic verification turns and landing queue (`multi_epic_landing_queue`)

- **`d3nexus landing-queue`** (`status`, `enqueue`, `claim`, `set-state`, `park`, `release`, `remove`, `reorder`, `pin-base`, `advise`, `install-hook`) coordinates epics using `<git-common-dir>/d3nexus/landing-queue/` (`queue.lock`, `state.json`, `pins/<epic>.json`) with zero daemons or background services.
- State is shared across all git worktrees and isolated Antigravity profiles; machine-wide heavy-gate turns live under `<real_home>/.d3nexus/locks/heavy_gate_turn.lock`.
- `AWAITING_OWNER` turns auto-park to `PARKED_READY` after `55 min` without merging, acknowledging, or discarding work; `PARKED_READY` `resume_priority` expires after `4h` (`PARKED_PRIORITY_TTL_SECONDS`).
- `d3nexus landing-queue advise` runs a read-only deterministic overlap-only ordering advisor when epics overlap; the queue works without it.
- `verify_polyglot_registry.py` records `base_mode` (`branch` / `pinned`) and `landing_certified`, diagnoses `base_ref_moved` cache misses and `BASE_MOVED_DURING_RUN`, and `check_code_impact.py` classifies `hot_shared_doc` divergence.
- `sync_contracts.py` adds `--allow-on-base`, `pre_acknowledged_live_snapshot` proof handling (Obs `2533`), and stale-snapshot reference warnings (Obs `2629`).
- Post-merge follow-ups (`7e3d3a13`) add the `4h` `PARKED_READY` priority TTL, remove `--all-rfcs` from the brief template, preserve `common_dir` in `_LandingQueueGateLink`, redact OSS handoff PICs in `package_epic.py`, and set `"gate_min_free_disk_gb": 5.0` in this kit's `.agents/quality/check_quality.json`.

### 1.2 Batch 2 documentation hygiene (`obs_batch2_docs_hygiene`)

- Consolidates ten recurring UI and test lessons into `skills/dev-implementation/references/ui-and-test-lessons.md`, linked via relative load-triggered pointers without raising any `SKILL.md` word or byte cap.
- Updates packaging, lifecycle, anchor (`#2-commit-message-format-universal-standard`), and portable `d3nexus` CLI references across skills; verified by `tests/test_ob2_docs_hygiene_integration.py` (section `72`).

### 1.3 Batch 3 reliability and exposure fixes (`obs_batch3_code_fixes`)

- Diff-scoped `E3` failure in `check_exposure.py` and profile-name masking in `run_task_checks.py` evidence tails.
- Review runner preserves Round 1 findings past `--diff-limit`, excludes `MEASURE` rows from `Needs` pre-checks, strips preload/loader flags from `NODE_OPTIONS` in sandboxed reviewers, and guides dirty checkouts to linked worktrees.
- Dispatch classifies expired CLI login as `auth_expired` and disables Claude auto-memory (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`).
- Adds `run_task_checks.py red --hold-back` recoverable backups, root `ruff.toml` + scaffold warning, shared `tests/_changelog_helper.py`, cross-file `path.md#anchor` checks in `scripts/verify.sh` (`md_heading_anchor_py`), and fixes for visual companion `choice()` persistence, `back_pressure.py` Gate 5 detection, prerequisite grounding, and thread-safe runner quota gating (section `73`).

### 1.4 Earlier unreleased changes shipped in `1.50.0`

- Claim/evidence rules (`claim_evidence_rules`), `test_suite_capabilities` and `GATE_NOTE:` downstream-test reporting, negative-proof `RED` tactics and `--replay` improvements, `land` / `worktree-gc` Cargo `target/` cleanup, clean git-archive installs for Kiro and Claude caches across profiles, `check-conflicts` git overlap checks, `dev_config.py review --epic` and `quota-check --review`, `RED_KIND: load-failure`, and dashboard/review-record truthfulness fixes.

---

## 2. What to Do After Updating

### 2.1 Refresh the installed plugin on each machine

- **Claude Code**:

  ```bash
  claude plugin marketplace update danhdue-agent-tools
  claude plugin update d3nexus@danhdue-agent-tools
  ```

- **Antigravity** (profiles sharing a symlink to `~/.gemini/config/plugins/d3nexus` update together):

  ```bash
  git -C ~/.gemini/config/plugins/d3nexus pull --ff-only
  ```

- **Codex**:

  ```bash
  codex plugin marketplace upgrade danhdue-agent-tools
  codex plugin add d3nexus@danhdue-agent-tools
  ```

- **Kiro CLI**:

  ```bash
  git -C /path/to/ai-agent-tools pull --ff-only
  /path/to/ai-agent-tools/scripts/install_kiro_power.sh v1.50.0
  ```

Reload the IDE window or start a new CLI session afterwards so `1.50.0` skills, hooks, and CLI subcommands load.

### 2.2 Settings

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `gate_min_free_disk_gb` (`.agents/quality/check_quality.json`) | `10.0` solo / `20.0` concurrent | Per-project free-disk floor (GiB) before heavy `epic`/`release` gates start (`ai-agent-tools` sets `5.0`) |
| `gate_min_free_memory_gb` (`.agents/quality/check_quality.json`) | built-in default | Optional per-project free-memory floor (GiB) for heavy gates |
| `D3NEXUS_GATE_MIN_FREE_DISK_GB` / `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` | unset | Per-run env override for the heavy-gate disk/memory floor (`0` disables) |
| `AWAITING_OWNER_TTL_SECONDS` (`scripts/landing_queue.py`) | `3300` (`55 min`) | Hold time before an unapproved `AWAITING_OWNER` turn auto-parks to `PARKED_READY` |
| `PARKED_PRIORITY_TTL_SECONDS` (`scripts/landing_queue.py`) | `14400` (`4h`) | Duration `PARKED_READY` keeps `resume_priority` before returning to normal order |

---

## 3. Known Limitations

- **Direct commits need opt-in hooks**: `integrate_branch.py land` enforces the queue turn unconditionally; direct commits/merges on base branches are guarded only when `d3nexus landing-queue install-hook` is installed. No server-side remote protection is provided.
- **No daemon or auto-merge**: turns are never auto-approved, auto-acknowledged, auto-merged, or auto-pushed.
- **Out-of-scope residuals**: `D3Nexus` manifests/tests, sibling-worktree `sync_task_status.py` writes (Obs `2619`), task amendment propagation (Obs `2636`), and flaky-test reruns / LCOV preservation (Obs `2628`) remain unchanged.
- **Baseline E3 exposure warnings**: pre-existing tracked files containing host profile names still warn on full-tree scans; only newly added lines in `--staged` / `--base` fail.

---

## 4. How This Release Was Verified

- **Pre-release targeted checks**: changelog/anchor/exposure tests (`test_cer_end_to_end_integration.py`, `test_gmt_end_to_end_integration.py`, `test_ob3_quality_and_changelog_integration.py`, `d3nexus check-exposure`).
- **Full kit verification**: `scripts/release.sh 1.50.0 --allow-dirty` runs `scripts/verify.sh` twice inside a clean detached worktree (before and after bumping the four manifests) and refuses to commit, tag, or push unless both runs pass.
- **Multi-epic landing queue Gate 4**: completed 74/74 suites plus `architecture`, `prove-tests`, and Claude `opus` cross-model review (2 rounds + minor sweep) prior to merge; post-merge follow-ups (`7e3d3a13`) passed contract validation, formatting, linting, typing, exposure check, and 10 targeted pytest suites (`146 passed`).

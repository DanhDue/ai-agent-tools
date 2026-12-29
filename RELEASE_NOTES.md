# Release Notes: d3nexus v1.50.1

- **Release Date:** December 30, 2026
- **Version:** `1.50.1`
- **Git Tag:** `v1.50.1`, `d3nexus--v1.50.1`

---

## Executive Summary

`v1.50.1` is a small patch release on top of `v1.50.0` that synchronizes the heavy-gate disk floor displayed by `d3nexus landing-queue status` with the actual floor enforced by `_host_heavy_semaphore.py`.

---

## 1. What Changed

- **`d3nexus landing-queue status` (`scripts/landing_queue.py`)**: `read_heavy_gate_status()` now resolves `disk_floor_gib` in the exact same order as `_host_heavy_semaphore.py`:
  1. `D3NEXUS_GATE_MIN_FREE_DISK_GB` environment override.
  2. Per-project `gate_min_free_disk_gb` in `.agents/quality/check_quality.json` (for example `5.0 GiB` in `ai-agent-tools`).
  3. Automatic `10.0 GiB` when running solo, or `20.0 GiB` when another live `heavy_quality_slot_*.lock` is held on the machine.
- **Tests**: Updated `tests/test_mlq_landing_queue_integration.py` and added a 4-case precedence unit test in `tests/test_mlq_landing_queue_unit.py`.

---

## 2. What to Do After Updating

Refresh the installed plugin on each machine (Claude Code, Antigravity, Codex, Kiro CLI) and reload the IDE window or open a new CLI session so `1.50.1` loads. No project configuration changes are required.

---

## 3. How This Release Was Verified

- Targeted checks: `ruff format --check`, `ruff check`, `mypy`, `check_document.py`, `d3nexus check-exposure --staged`, and 30 passing tests across `test_mlq_landing_queue_unit.py`, `test_mlq_landing_queue_integration.py`, and `test_mlq_end_to_end_acceptance_integration.py`.
- Full kit verification: `scripts/release.sh 1.50.1 --allow-dirty` runs `scripts/verify.sh` on a clean detached worktree before and after bumping the four manifests.

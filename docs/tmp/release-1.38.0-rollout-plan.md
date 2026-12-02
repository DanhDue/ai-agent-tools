# Release 1.38.0 and per-repo Gate 4 rollout plan

Recorded 2026-12-02. Status: **Step 1 done** — release 1.38.0 was published on 2026-12-02
(commit `0e7cee98`, tags `v1.38.0` and `d3nexus--v1.38.0`, pushed to `origin/main`), by decision
of the repository owner. **Step 2 is open**: run each repository's prompt at an epic boundary.

## What release 1.38.0 contains

| Epic | Merge commit | Measured result | Known gaps |
|---|---|---|---|
| `gate4_throughput` | `be65de4d` | Kit Gate 4 from about 700 s to 118-138 s | `capability_cache` is opt-in and enabled in no repository yet; the new gate order (`pr` before review, `epic` after convergence) was recorded as not yet exercised on a real epic |
| `lifecycle_token_economy` | `732d47d1` | Headless worker first call from 48.4K to 29.0K tokens (target at most 30K) | The 50% cache-read reduction (G1) is not measured; runner-first AUTO MODE moved to a follow-up epic |
| Plan `gate4_host_contention` | `16cb567b` | Kit Gate 4 with the host load gate: median 116.1 s against 116.3 s without it; busy host returns `BLOCKED` `host_busy` in about 1 s | Agents are told to rerun on `host_busy` by the skills only; the lifecycle runner does not classify it yet; the gate was measured only on the kit, not on a repository whose single run exceeds the 600 s wait budget |

## Step 1: release the plugin as 1.38.0 (done)

The release refreshed the Claude Code plugin, the Antigravity plugin clone and the Codex
marketplace on this host, so sessions in other repositories pick up 1.38.0 from their next start.
On any other machine run only step 4 of `scripts/release.sh`.

Checklist that was applied before `scripts/release.sh 1.38.0`:

1. `lyrics-sync` and `nexus` have finished their design stage (the resume condition above).
2. Add a dated `## 1.38.0` section to `CHANGELOG.md`; `release.sh` requires it. The notes must say
   that Gate 4 can now return `BLOCKED` with code `host_busy` on an overloaded host, that this
   means run it again later and never start a fix round, and name the settings
   `D3NEXUS_HOST_LOAD_MAX`, `D3NEXUS_HOST_MEMORY_GATE` and `D3NEXUS_HOST_LOAD_WAIT`.
3. Branch `feat/bg-task-watchdog-and-stall-detection` (3 commits, worktree
   `.worktrees/bg_task_watchdog_and_stall_detection`) does not go into 1.38.0. Decided on
   2026-12-02: it stays unmerged as reference material for the runner-first AUTO MODE epic.
4. Check the Antigravity plugin clone for local patches before the release pulls into it.
5. Set the upstream of `main`. The release pushes, so it needs explicit permission from the
   repository owner.
6. `scripts/verify.sh` passes.

## Step 2: run the plan in each repository

Each prompt below is pasted into a session opened in the target repository, never run from this
one. The session uses `/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` and stops for
design approval before it edits anything. Every prompt requires the released plugin, a clean
working tree and no epic in flight.

Recommended order, lowest risk first:

| Order | Repository | Prompt | Main content | State on 2026-12-02 |
|---|---|---|---|---|
| 1 | `android_digital_wallet` | [android-native-gate4-speed-plan-prompt.md](android-native-gate4-speed-plan-prompt.md) | `heavy_capabilities`; no `capability_cache` | Clean |
| 2 | `ios_digital_wallet` | [ios-native-gate4-speed-plan-prompt.md](ios-native-gate4-speed-plan-prompt.md) | `heavy_capabilities`, reorder, cache for `architecture` | Clean |
| 3 | `nexus` | [nexus-gate4-speed-plan-prompt.md](nexus-gate4-speed-plan-prompt.md) | Cache for `test`, reorder | 7 modified files |
| 4 | `D3Nexus` | [d3nexus-gate4-speed-plan-prompt.md](d3nexus-gate4-speed-plan-prompt.md) | Per-capability cache, retire the repository-local cache runner | Clean, 4 worktrees |
| 5 | `lyrics-sync` | [lyrics-sync-gate4-speed-plan-prompt.md](lyrics-sync-gate4-speed-plan-prompt.md) | Distinct `coverage` exit codes, cache, measure `-n 8` | 38 modified files, 3 worktrees |

Reason for the order: Android declares no cache, so it only exercises `heavy_capabilities` and
fail-fast. iOS is the first real use of `capability_cache`, on a single capability, so a defect in
that feature shows up at the smallest scope.

The baselines and repository states inside the prompts were measured on 2026-12-01. Re-check each
repository's state before pasting its prompt; step 1 of every prompt re-measures the baseline.

## Not part of these two steps

- Follow-up epic: runner-first AUTO MODE (`[SE-12]` in the `lifecycle_token_economy` HLD). G1 is
  measured there. Its inputs now also include idle-stall detection for dispatched models (the
  unmerged branch `feat/bg-task-watchdog-and-stall-detection` is reference material, not a merge
  candidate) and routing `host_busy` to wait-and-retry.
- Two older kit-side prompts in this directory, dated 2026-11-30, are separate work:
  [d3nexus-quality-check-adaptation-prompt.md](d3nexus-quality-check-adaptation-prompt.md) and
  [ios-native-quality-check-adaptation-prompt.md](ios-native-quality-check-adaptation-prompt.md).

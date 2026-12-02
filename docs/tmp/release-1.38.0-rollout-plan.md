# Release 1.38.0 and per-repo Gate 4 rollout plan

Recorded 2026-12-02. Status: **on hold** by decision of the repository owner. Resume when
`lyrics-sync` and `nexus` have finished the design stage of their in-flight epics.

## What is waiting to be released

`main` is 80+ commits ahead of `origin/main` (release 1.37.0). Nothing has been pushed and `main`
has no upstream configured.

| Epic | Merge commit | Measured result | Known gaps |
|---|---|---|---|
| `gate4_throughput` | `be65de4d` | Kit Gate 4 from about 700 s to 118-138 s | `capability_cache` is opt-in and enabled in no repository yet; the new gate order (`pr` before review, `epic` after convergence) was recorded as not yet exercised on a real epic |
| `lifecycle_token_economy` | `732d47d1` | Headless worker first call from 48.4K to 29.0K tokens (target at most 30K) | The 50% cache-read reduction (G1) is not measured; runner-first AUTO MODE moved to a follow-up epic |

## Step 1: release the plugin as 1.38.0

Why it waits: a release refreshes the Antigravity plugin clone at once, so an epic in flight in
another repository would change kit version mid-epic.

Checklist before `scripts/release.sh 1.38.0`:

1. `lyrics-sync` and `nexus` have finished their design stage (the resume condition above).
2. Add a dated `## 1.38.0` section to `CHANGELOG.md`; `release.sh` requires it.
3. Decide whether branch `feat/bg-task-watchdog-and-stall-detection` (3 commits, worktree
   `.worktrees/bg_task_watchdog_and_stall_detection`) goes into 1.38.0 or a later release.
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
| 3 | `nexus` | [nexus-gate4-speed-plan-prompt.md](nexus-gate4-speed-plan-prompt.md) | Cache for `test`, reorder | 19 modified files |
| 4 | `D3Nexus` | [d3nexus-gate4-speed-plan-prompt.md](d3nexus-gate4-speed-plan-prompt.md) | Per-capability cache, retire the repository-local cache runner | Clean, 5 worktrees |
| 5 | `lyrics-sync` | [lyrics-sync-gate4-speed-plan-prompt.md](lyrics-sync-gate4-speed-plan-prompt.md) | Distinct `coverage` exit codes, cache, measure `-n 8` | 38 modified files, 2 worktrees |

Reason for the order: Android declares no cache, so it only exercises `heavy_capabilities` and
fail-fast. iOS is the first real use of `capability_cache`, on a single capability, so a defect in
that feature shows up at the smallest scope.

The baselines and repository states inside the prompts were measured on 2026-12-01. Re-check each
repository's state before pasting its prompt; step 1 of every prompt re-measures the baseline.

## Not part of these two steps

- Follow-up epic: runner-first AUTO MODE (`[SE-12]` in the `lifecycle_token_economy` HLD). G1 is
  measured there.
- Two older kit-side prompts in this directory, dated 2026-11-30, are separate work:
  [d3nexus-quality-check-adaptation-prompt.md](d3nexus-quality-check-adaptation-prompt.md) and
  [ios-native-quality-check-adaptation-prompt.md](ios-native-quality-check-adaptation-prompt.md).

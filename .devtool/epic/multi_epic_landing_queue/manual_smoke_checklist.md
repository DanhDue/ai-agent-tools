# Manual Smoke Walkthrough Checklist: Multi Epic Landing Queue

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | epic-a enqueues with review_done_at=2026-12-29T14:00:00Z from worktree A and epic-b enqueues with review_done_at=2026-12-29T14:05:00Z from worktree B | both worktrees read the identical <git-common-dir>/d3nexus/landing-queue/state.json, d3nexus landing-queue status --json lists epic-a at position 1 and epic-b at position 2, and claim --epic epic-a succeeds while claim --epic epic-b exits 2 |
| 2 | CLI / Workspace Root | d3nexus landing-queue status and status --all-repos --json run | output names the holder repository, epic slug, phase, pid, elapsed time, free disk vs 20.0 GiB, active turn state and pin, queue positions, and parked entry, and omits account profile names, emails, and D3NEXUS_LANDING_TOKEN |
| 3 | CLI / Workspace Root | d3nexus landing-queue advise --json runs | it outputs the exact deterministic rank order honoring depends_on -> pass_over_count >= 2 -> owner_priority -> (is_unit0_shared_only, -overlapped_peers, total_changed_files, -(domains+migrations)) -> review_done_at, includes per-swap reasons, and leaves state.json unmodified |
| 4 | CLI / Workspace Root | both call acquire_heavy_gate_turn() against the shared host lock directory | resolve_lock_dir() resolves both to <tmp>/.d3nexus/locks, only one process holds heavy_gate_turn.lock at any instant, the second waits until release, and heavy_gate_holder.json is cleared upon release |
| 5 | CLI / Workspace Root | --mark-pre-review-complete runs, followed by --finalize-pre-review --epic-dir <dir> --base-ref develop while rev(develop) == <pin_sha> and merge_base matches | the Pre-Review receipt records base_mode: "pinned" and landing_certified: false, --mark-pre-review-complete succeeds, and --finalize-pre-review upgrades the receipt to base_mode: "branch" and landing_certified: true |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

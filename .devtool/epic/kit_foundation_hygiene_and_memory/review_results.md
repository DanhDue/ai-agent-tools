# Cross-Model Review: kit_foundation_hygiene_and_memory

## Round 1

- **Date**: 2026-12-17T01:26:07Z
- **SHA**: d619f8b5b8c2b6add6856417df143a7024e59e49
- **Base**: 79c5dde3
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=0.0%, 7D=84.0%, status=EXHAUSTED — status=EXHAUSTED)
- **Position**: concerns
- **Strongest-Objection**: complete_feature_and_rotate` now runs `git rm --cached` against every discovered `.devtool` dir, including sibling `REPOS` checkouts and the primary checkout or other linked worktrees, staging index deletions outside the active git tree contrary to CRITICAL_RULES §7.
- **Raw log**: `build/reviews/kit_foundation_hygiene_and_memory_code_round1_d619f8b.raw.log`

### Red-Team Top-3 Risks

1. Autonomous index mutation in adjacent repos / primary checkout during `--complete` leaves staged deletions that can be swept into an unrelated commit or dirty the tree before Stage 4 integration.
2. Compact snapshot strips the `## Next Immediate Step` / `## Repo/Task Status` headings, so the surviving bullets are unlabelled and the next step is indistinguishable from status — undermining Obs 2269's intent.
3. Substring `"quota"` and `\bstop(?:ped)?\b` paused-status matching silently retains pending decisions for ordinary progress statuses, with no notice to the operator.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/resume_context.py:complete_feature_and_rotate (`_untrack_if_ignored(devtool_dir.parent, target_file)` inside the `deduped_dirs` loop) | `git rm -f --cached` runs in every candidate repo (`root/<r>` for `REPOS`, primary checkout, other linked worktrees), staging deletions outside the active git tree (CRITICAL_RULES §7). Proposed: only call `_untrack_if_ignored` when `devtool_dir.parent.resolve()` equals the active tree (`(worktree_root or root).resolve()`, or at most `primary_root` of the same repo). Skip sibling `REPOS` dirs and other worktrees, and add a negative test covering a sibling repo with a force-added ignored state file. | fixed in dda8135b |
| 2 | Minor | scripts/resume_context.py:_prioritize_state_snapshot_lines | section headings are dropped, so the next-step and status bullets render unlabelled in `--compact` (e.g. "- Continue task execution" vs "- [FULL-AUTO] Stage 3: …"). Proposed: prefix the kept body lines with short labels (`Next: …`, `Status: …`) or keep compact one-word headings within the byte budget. |  |
| 3 | Minor | scripts/resume_context.py:_WRAPPED_CONTINUATION_RE | blockquoted wrapped status continuations (`> **Status**: Draft\n>   wrapped`) are not consumed, so the dangling line survives stamping (probed). Proposed: allow an optional `>\s*` prefix on continuation lines when the status line itself is blockquoted. | fixed in dda8135b |
| 4 | Minor | scripts/resume_context.py:_is_paused_status | the bare substring `"quota"` and `\bstop(?:ped)?\b` match statuses that are not paused ("Implemented quota-check fix", "Fixed stop-loss calc" → True), so `--state` silently keeps pending decisions. Proposed: match `quota` only as a whole word or as a pause phrase (e.g. `\bquota\s+(?:low\|stop\|exhausted)\b`), and keep `stop` for status-shaped phrases. | fixed in dda8135b |
| 5 | Minor | scripts/observation_log_tools.py:_obs_id_lock | `.obs.lock` is created inside `observation-log/`, which shows up as an untracked file in a consumer repo that tracks `skill-observations/`. Proposed: create the lock under `archive/` next to `.id-floor`, or document a `.gitignore` entry in `observation-log.md`. | fixed in dda8135b |
| 6 | Minor | skills/dev-lifecycle/SKILL.md, skills/cross-model-review/SKILL.md, skills/principal-review/SKILL.md, skills/dev-implementation/SKILL.md, skills/dev-brainstorming/** (commit d619f8b5) | out-of-scope rewording of behaviour docs with no owning task and no in-repo test pinning the new literals; the dev-lifecycle red-flag split changes its meaning. Proposed: record the justification (which gate or check required these literals) in handoff.md for the human read, or revert the unpinned rewordings. |  |

Raw output:

```text
Position: concerns
Strongest-Objection: `complete_feature_and_rotate` now runs `git rm --cached` against every discovered `.devtool` dir, including sibling `REPOS` checkouts and the primary checkout or other linked worktrees, staging index deletions outside the active git tree contrary to CRITICAL_RULES §7.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-17T01:48:46Z
- **SHA**: 21bd21035ccae517daedd34aaae06cd2cc70fef2
- **Base**: 79c5dde3
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=0.0%, 7D=84.0%, status=EXHAUSTED — status=EXHAUSTED)
- **Scope**: delta from round 1 (d619f8b)
- **Position**: concerns
- **Strongest-Objection**: Running the blockquote-only status pattern first across the whole document makes `--complete` stamp a later quoted `Status` line instead of the document's real status header, which round 1 got right.
- **Raw log**: `build/reviews/kit_foundation_hygiene_and_memory_code_round2_21bd210.raw.log`

### Red-Team Top-3 Risks

1. Standalone specs or plans with a top-level status and a later blockquoted `Status` callout get the wrong line stamped, and the quoted content is lost.
2. Lines like `> Status:` in quoted body text are now eligible for stamping, which widens the scope beyond the HP-05 contract.
3. Bare whole-word `quota` in a status (for example "Implemented quota fix") still keeps a pending decision on `--state`.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/resume_context.py:_stamp_status_done_in_doc (status_patterns order, blockquote pattern first) | the blockquote pattern is searched over the whole document before the top-level patterns, so a later `> **Status**:` or `> Status:` line is stamped instead of an earlier top-level `**Status**:` header, and the quoted text is overwritten. Proposed: pick the earliest match across all patterns, e.g. `min((m for p in pats if (m := p.search(text))), key=lambda m: m.start())`, and substitute only that span; add an HP-05 test with a header followed by a blockquoted Status line. | fixed in 2a864586 |

Raw output:

```text
Position: concerns
Strongest-Objection: Running the blockquote-only status pattern first across the whole document makes `--complete` stamp a later quoted `Status` line instead of the document's real status header, which round 1 got right.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-17T02:02:59Z
- **SHA**: b494a164ed3cffaa8ea3d9a73ba4ebacc9a26b5e
- **Base**: 79c5dde3
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Scope**: convergence from round 2 (21bd210)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/kit_foundation_hygiene_and_memory_code_round3_b494a16.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```

---
name: finishing-a-development-branch
description: Use when implementation is complete, all tests pass, and you need to decide how to integrate the work
---

# Finishing a Development Branch

## Overview

**Core principle:** Verify tests → Detect environment → Present options → Update onto base → Execute choice → Clean up.

**Integration rule:** conflicts are resolved on the branch, inside its worktree, never on the base
branch. The base only ever receives a `--no-ff` merge whose tree is exactly the tree that passed
verification. `integrate_branch.py` enforces this; do not integrate by hand.

**Announce at start:** "I'm using the finishing-a-development-branch skill to complete this work."

Resolve the paths this skill uses. `SKILL_DIR` is the directory this `SKILL.md` was loaded from —
vendored under `.agents/skills/` in some projects, inside a plugin install in others, so never
hardcode it:

```bash
SKILL_DIR=<absolute path of the directory containing this SKILL.md>
INTEGRATE="$SKILL_DIR/resources/scripts/integrate_branch.py"
```

Shell variables do not survive between separate tool calls: set both in the same command that uses
them, or write the absolute paths out.

```mermaid
flowchart TD
    TESTS["Step 1: Verify Tests Passing"] --> DETECT["Step 2: Detect Environment (Worktree vs Repo)"]
    DETECT --> BASE["Step 3: Determine Base Branch"]
    BASE --> OPTS["Step 4: Present Options (Merge / PR / Keep)"]
    OPTS --> EXEC{"Step 5: User Choice"}
    EXEC -->|"1. Merge Locally"| ARCHIVE["Pre-Finish Hook: archive done tasks and commit"]
    EXEC -->|"2. Push and Create PR"| ARCHIVE
    EXEC -->|"3. Keep As-Is"| KEEP["Preserve branch and worktree (tasks remain in done/)"]
    ARCHIVE --> UPDATE["Update onto Base: preflight, rebase, verify by tier"]
    UPDATE -->|"Option 1"| LAND["integrate_branch.py land"]
    UPDATE -->|"Option 2"| PUSH["git push -u and forge PR create"]
    LAND --> CLEANUP["Step 6: Worktree Cleanup and Delete Branch"]
    PUSH --> RETAIN["Retain worktree for PR review iteration"]
```


## Step 1: Verify Readiness / Tests

- **In-Lifecycle Epic Mode (entering from `dev-lifecycle` / `dev-implementation` after Gate 4 `🟢 LGTM` & unified Gate 5 + Finish choice)**:
  - Do **not** redundantly run the full repository test suite (`Test All`) here before archiving tasks and rebasing onto `<base-branch>`. Verify that Gate 4 (`audit_epic.py` + Blast-Radius `Integration results:` + `@quality_check` with `profile: "epic"`) already passed on `HEAD` (or verify `python3 scripts/resume_context.py --check-gate 4 --epic <epic_slug>`), then proceed directly to Step 2. In interactive Stage 3/4 sessions, Role 2.2 Orchestrator may delegate `archive-done --epic-dir <epic_dir>`, rebase/`verify-tier`, and `integrate_branch.py land` to a Role 2.3 `stage4-integrator` subagent (`resume_context.py --emit-prompt brief --brief-role stage4-integrator --epic <epic_slug>`). Archiving sets HLD `- **Status**: Done`, releasing the epic's `d3nexus back-pressure` queue slot once landed. If the user already selected Option 1, 2, or 3 in `dev-implementation` Phase 4.1's unified Gate 5 + Finish prompt, skip Step 4 (never re-present the menu) and execute their choice in Step 5. Step 5 (`Update onto Base`, Step 4 `verify-tier`) selects verification by tier: `verify-tier == noop` reuses a valid `build/quality/gate4_receipt.json` in `0s` when the working tree is clean and the receipt ran (or was bound via `--finalize-pre-review` or `--rebind-if-code-unchanged`) on `HEAD` or its parent immediately preceding the Stage 4 archival commit, whereas `clean` and `conflicts` run Step 5 verification on the post-archival, post-rebase tree right before `integrate_branch.py land`.
- **Standalone / Non-Epic Branch Mode**:
  - Run the project's test suite (`npm test` / `cargo test` / `pytest` / `go test ./...`).
  - When `shared-contracts/` exists in the repository, run `python3 "$SKILL_DIR/../sync-shared-contracts/resources/scripts/sync_contracts.py" check` and `diff-check --base-ref <base-branch>` (and verify any touched behavioral triggers in `architecture_and_flow.md` against call sites) before presenting the Finish menu.
  - Before committing any archival or final commit, cross-check every commit-message bullet against `git diff --cached --stat` / `git diff --cached` so no dropped or unedited file is claimed.
  - **If tests fail**, report the failures and stop — the menu comes after a green suite:

```text
Tests failing (<N> failures). Must fix before completing:

[Show failures]
```

**If verification passes:** continue to Step 2.

## Step 2: Detect Environment

```bash
GIT_DIR=$(cd "$(git rev-parse --git-dir)" 2>/dev/null && pwd -P)
GIT_COMMON=$(cd "$(git rev-parse --git-common-dir)" 2>/dev/null && pwd -P)
# Capture now, while still inside the workspace — Step 5 changes directory
# before cleanup (Step 6) needs this value
WORKTREE_PATH=$(git rev-parse --show-toplevel)
```

This determines which menu to show and how cleanup works:

| State | Menu | Cleanup |
|-------|------|---------|
| `GIT_DIR == GIT_COMMON` (normal repo) | Standard 3 options | No worktree to clean up |
| `GIT_DIR != GIT_COMMON`, named branch | Standard 3 options | Provenance-based (see Step 6) |
| `GIT_DIR != GIT_COMMON`, detached HEAD | Reduced 2 options (no merge) | Externally managed — leave in place |

## Step 3: Determine Base Branch

The base branch is whatever this work forked from — usually named in the
plan, the conversation, or the branch's upstream. If it is not already
known, ask: "This branch split from <your best guess> - is that correct?"
Confirm before merging: merging into the wrong base is expensive to undo.

## Step 4: Present Options

**Normal repo and named-branch worktree — present exactly these 3 options:**

```text
Implementation complete. What would you like to do?

1. Merge back to <base-branch> locally
2. Push and create a Pull Request
3. Keep the branch as-is (I'll handle it later)

Which option?
```

**Detached HEAD — present exactly these 2 options:**

```text
Implementation complete. You're on a detached HEAD (externally managed workspace).

1. Push as new branch and create a Pull Request
2. Keep as-is (I'll handle it later)

Which option?
```

Present the menu exactly as written — concise, with every option coming
from the list above. When a native worktree tool entered this workspace, append `and remove the worktree` to option 1, so one answer carries the merge and the removal consent. Before pausing for Choice A, record `python3 scripts/resume_context.py --pending-decision "Choose Stage 4 integration option" --decision-kind finish --epic <epic_slug>` (cleared automatically when the decision is acted upon). Discarding the work happens only in response to your
human partner explicitly asking for it (see "If your human partner asks to
discard the work" below). Wait for their answer; the integration decision
is theirs.

## Step 5: Execute Choice

### Pre-Finish Hook: Epic Archival & Kanban Clean-up

Before executing **Option 1 (Merge)** or **Option 2 (Push & PR)**:

1. **Epic Archival & Kanban Clean-up**: If the workspace contains completed tasks in `.devtool/features/done/`, archive them into their respective epic directory. List the remaining open items first, then ask whether the work is finished as its own question; never bundle it into a commit or ledger prompt, because `--complete` records the epic as done:

```bash
SYNC_SCRIPT="$SKILL_DIR/../dev-implementation/resources/scripts/sync_task_status.py"
RESUME_SCRIPT="scripts/resume_context.py"
if ls .devtool/features/done/task_*.md 1>/dev/null 2>&1; then
  if [ ! -f "$SYNC_SCRIPT" ]; then
    echo "STOP: done tasks exist but $SYNC_SCRIPT is missing" >&2
  else
    python3 "$SYNC_SCRIPT" archive-done --epic-dir <epic_dir>
    if [ -f "$RESUME_SCRIPT" ]; then
      python3 "$RESUME_SCRIPT" --complete "<epic_slug>" "<milestone_summary>"
    fi
    git add .devtool/ docs/ 2>/dev/null || true
    git commit -m "[EPIC] Complete epic and archive done tasks" -m "- archive done tasks into .devtool/epic/<epic_dir>
- update epic status to Done in the HLD
- clean up .devtool/features/done and docs/superpowers" 2>/dev/null || true
  fi
fi
```

If it prints `STOP`, report it to your human partner and do not continue: integrating without the
archival leaves completed tasks stranded in `done/`.

2. **Standalone `docs/superpowers/plans/` Branch Completion**: When no `.devtool/features/done/task_*.md` tasks exist and a standalone `docs/superpowers/plans/*<slug>*.md` plan was implemented on this branch, run `python3 scripts/resume_context.py --complete "<slug>" "<milestone_summary>"` and commit `.devtool/PROJECT_LEDGER.md` + `docs/superpowers/` before rebasing/landing.

This guarantees:
- Tasks remain visible in the **DONE** column on the Kanban dashboard throughout development and review.
- Archival, link rewriting, and status transition to `Done` occur cleanly and are committed to the branch before it is merged or pushed to a PR.
- If the user selects **Option 3 (Keep As-Is)**, tasks remain untouched in `.devtool/features/done/` so the developer can continue tracking them on the Kanban board.

### Update onto Base (Options 1 and 2)

Runs after the archival commit, from the branch's worktree (or the repository, for a normal repo).
It brings in everything that landed on the base since this branch split off, resolves conflicts here
on the branch, and re-verifies the result. Nothing touches the base branch during this section.

Skip this section on a detached HEAD. When preflight warns that the branch `has already been
pushed`, skip steps 2 and 3 and tell your human partner why: rebasing a pushed branch needs a
force-push. Step 4 still runs and gives the candidate sha.

1. **Preflight** — read-only:

   ```bash
   python3 "$INTEGRATE" preflight --base <base-branch>
   ```

   Show your human partner the upstream commits, the upstream epics and the predicted tier. If the
   warnings say the base has diverged from its upstream, stop and ask. If a rebase or merge is
   already in progress (`predicted tier: rebase-in-progress` or `merge-in-progress`), continue or
   abort it; never start another. If preflight reports `sha_pinned_refs` (branch commit SHAs pinned
   in `.devtool/GATE_LEDGER.md` or `.devtool/epic/*/handoff.md`), prefer `--strategy merge` in step
   2 so pinned SHAs are preserved. If the fetch failed, ask before landing.

2. **Rebase (or merge-base-into-branch):**

   ```bash
   python3 "$INTEGRATE" rebase --base <base-branch>
   # When preflight warns on SHA-pinned handoff/ledger refs (or history must not be rewritten):
   python3 "$INTEGRATE" rebase --base <base-branch> --strategy merge
   ```

   On exit 2, resolve the listed conflicts with the
   [conflict playbook](references/conflict-playbook.md), then run
   `python3 "$INTEGRATE" rebase --continue --base <base-branch>` and repeat until it exits 0. Your
   human partner may ask for `rebase --abort` at any point; it restores the branch to
   `backup/<feature-branch>` (handling both rebase and `--strategy merge` runs cleanly). Any other
   non-zero exit — stop and report the output.

3. **Re-bootstrap** the worktree when preflight reported `bootstrap required: True` (for d3nexus
   mobile projects, the platform bootstrap in `dev-implementation` Phase 1 step 5), and regenerate
   any `regenerate` files as the playbook describes.

4. **Measure and verify:**

   ```bash
   python3 "$INTEGRATE" verify-tier --base <base-branch>
   ```

   `verify-tier` also emits `changed_test_files` (`ACMR` test files changed relative to the base
   merge-base) so post-rebase and post-merge runs can confirm every branch test file was collected.
   `base_behind` is the number of commits on the base that the branch lacks. When it is not `0`, go
   back to step 1 before you spend time on verification: `land` would refuse the result.

   | Tier | Verification before integrating |
   |------|---------------------------------|
   | `noop` | Reuse the existing `build/quality/gate4_receipt.json` verdict in `0s` only if the tracked working tree is clean (`verify-tier` emits an uncommitted-changes warning when dirty, disqualifying receipt reuse) and the receipt ran (or was bound via `--finalize-pre-review` or `--rebind-if-code-unchanged`, which excludes grading/contract files such as `task_*.md`, `bdd_scenarios.md`, and `docs/superpowers/`) on this sha, or on its parent when the only newer commit is the Stage 4 archival commit; any non-PASS `epic`/`release` run invalidates (unlinks) stale `gate4_receipt.json`, otherwise run the `clean` row's verification |
   | `clean` | Full test suite (the 3-tier suite for d3nexus mobile projects), `impact-analysis` Check 2, and a check that the run included the integration tests of every epic on the regression checklist |
   | `conflicts` | The invoking lifecycle's full gate: `quality_check` for code, `doc_quality_check` for documents, the full test suite outside a lifecycle |

   Any code-tree change since Gate 4, including one that arrives through a base merge, invalidates
   `negative_proof.json`. Re-prove in one `gate4-verifier` brief, in this order: `d3nexus prove-tests`,
   `audit_epic.py --require-proof`, traceability, the epic quality run, then `--mark-gate4-complete`.

   If verification is red, stop. The branch and worktree stay; fix in the worktree, commit, and
   rerun `verify-tier` and its verification. Note the `candidate sha` of the green run.

### Option 1: Merge Locally

Run `land` inside a subshell rooted at `$WORKTREE_PATH` (so the outer shell never remains parked inside a directory Step 6 is about to remove):

```bash
(cd "$WORKTREE_PATH" && python3 "$INTEGRATE" land --base <base-branch> --verified <candidate-sha> \
  --title "[<SCOPE>] Merge <feature-branch>")
```

**Landing-queue turn enforcement (`cmd_land`), `park`, and opt-in hooks:**
- **Exclusive turn guard**: With an empty queue and no `active_turn`, `cmd_land` creates an ephemeral turn automatically. When another epic holds `active_turn`, `cmd_land` refuses with exit `3` naming the holder. Only explicit owner override `--break-turn --confirm-text "<reason>"` bypasses the turn, logging an auditable entry in queue history.
- **Receipt certification**: `cmd_land` refuses `base_mode: "pinned"` or `landing_certified: false` receipts with exit `3` (`pinned_base_not_landing_certified`).
- **Lease & rollback**: Under `queue.lock`, `cmd_land` transitions `active_turn` to `LANDING` and exports `D3NEXUS_LANDING_TOKEN`. If the merge fails, `LANDING` rolls back to `AWAITING_OWNER`. On success, it marks `LANDED`, deletes `pins/<epic>.json`, clears `active_turn`, and increments `pass_over_count` for eligible skipped `QUEUED` epics.
- **Parking (`55 min` auto-park)**: Manually yield a turn via `d3nexus landing-queue park --epic <epic_slug>`. Leaving `active_turn` in `AWAITING_OWNER` past `55 min` auto-parks it to `PARKED_READY` without merging, acknowledging, or discarding work; it resumes ahead of new arrivals.
- **Opt-in local git hooks**: `d3nexus landing-queue install-hook [--base <branch>] [--uninstall]` installs chained `pre-commit` / `pre-merge-commit` wrappers that block direct commits/merges on the base branch without a matching `D3NEXUS_LANDING_TOKEN` during another epic's active turn; `--uninstall` removes only the wrapper and restores the original hook.

| Exit | Meaning | Next |
|------|---------|------|
| `0` | Landed; `build cache` in the report lists each Cargo `target/` that was deleted or kept ([rules](../rust-quality-check/references/rust-build-cache.md#after-a-merge)) | Clean up |
| `1` | A git command failed, for example a commit-msg hook rejected the merge; the merge was aborted and the base is unchanged | Stop and report |
| `3`, dirty files collide with the merge | The base checkout holds uncommitted copies of files the merge changes | `land` sets added rows of `.devtool/*LEDGER.md` aside and puts them back itself. When it says that `the ledger rows cannot be set aside`, follow its message and never discard a row. Otherwise, if every colliding file is under `.devtool/` or `docs/superpowers/` (copies the archival script writes into every checkout), restore the tracked ones with `git -C <checkout> restore --source=HEAD --staged --worktree -- <files>`, delete the untracked ones, and land again. Any other colliding file: stop and ask |
| `3`, ledger rows of an earlier landing wait | A landing was killed before it put the rows back | Run `python3 "$INTEGRATE" restore-ledgers --base <base-branch>`, then land again. Do the same after a landing that warns `run restore-ledgers` |
| `3`, the epic is not closed | Every task of an epic on this branch is done, but neither its HLD status nor `PROJECT_LEDGER.md` says so | Run the Pre-Finish Hook on the branch, commit, verify the new tip and land again. Add `--allow-open-epic <slug>` only when your human partner wants the epic to stay open |
| `3`, the base has moved | Something landed while you verified | Back to Update onto Base step 1. If the rebase was skipped because the branch was already pushed, stop and ask instead |
| `4` | Postcondition failed; the base was rolled back | Stop and report |

The title follows the [Commit Message Format](../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard);
the script writes the body and never adds a trailer. Act on every line under `warnings` in the
report: it names a standalone design or plan that still needs its `PROJECT_LEDGER.md` row.

Once landed, in a worktree that a native tool entered, do not `cd` out and do not run `git -C "$MAIN_ROOT"`: leave via the native exit tool, which removes the worktree under the consent given with option 1. The session is then back in the main checkout; delete the branch and its backup there if the tool left them. Elsewhere: move out of the worktree, run cleanup with explicit `git -C "$MAIN_ROOT"` (never assuming the shell `cwd` survived worktree removal), delete the branch and its backup, and optionally run `d3nexus tune` on the main checkout to surface post-merge lifecycle/charter tuning advice:

```bash
MAIN_ROOT=$(git -C "$(git -C "$WORKTREE_PATH" rev-parse --git-common-dir)/.." rev-parse --show-toplevel)
cd "$MAIN_ROOT"
# Run Step 6 (worktree cleanup) here: a branch still checked out in a worktree cannot be deleted.
# Normal repo only: git -C "$MAIN_ROOT" checkout <base-branch>
git -C "$MAIN_ROOT" branch -d <feature-branch>
git -C "$MAIN_ROOT" branch -D backup/<feature-branch> 2>/dev/null || true
```

For an epic with an HLD, close the observations its `## Observations Addressed` table lists. From the main checkout run `d3nexus obs-close-epic <epic_dir> --base <base>` and report its output. Exit `2` goes to your human partner and does not undo the merge.

After the merge, scan the epic folder (English files only) for follow-up files and count the items that no card names. Offer to write the cards: one per item with a visible effect, one grouping the rest. If your human partner declines, report the count of uncarded items.

### Option 2: Push and Create PR

After Update onto Base is green (for an already-pushed branch only step 4 runs), or was skipped for a detached HEAD:

```bash
git push -u origin <feature-branch>
# From a detached HEAD, name the new branch on the remote:
# git push origin HEAD:refs/heads/<new-branch>
```

Then create the pull/merge request against <base-branch> with the forge's
tooling — its CLI if one is available, or the creation URL most forges
print when you push — following the repo's PR template and conventions if
present, and report the URL to your human partner.

Keep the worktree — your human partner iterates on PR feedback there.

For an epic with an HLD, print `d3nexus obs-close-epic <epic_dir> --base <base>` for your human partner, to run from the main checkout after the pull request is merged and fetched.

### Option 3: Keep As-Is

Report: "Keeping branch <name>. Worktree preserved at <path>."

### If your human partner asks to discard the work

This path exists only as a response to an explicit request to throw the
work away. Confirm first:

```text
This will permanently delete:
- Branch <name>
- All commits: <commit-list>
- Worktree at <path>

Type 'discard' to confirm.
```

Wait for that exact confirmation. When it arrives:

```bash
MAIN_ROOT=$(git -C "$(git -C "$WORKTREE_PATH" rev-parse --git-common-dir)/.." rev-parse --show-toplevel)
cd "$MAIN_ROOT"
```

Then clean up the worktree (Step 6) and force-delete the branch and any backup:

```bash
git -C "$MAIN_ROOT" branch -D <feature-branch>
git -C "$MAIN_ROOT" branch -D backup/<feature-branch> 2>/dev/null || true
```

## Step 6: Cleanup Workspace

**Runs for Option 1 and confirmed discards.** Options 2 and 3 always
preserve the worktree. Both callers have already changed directory to the
main repo root — worktree removal must run from outside the worktree —
and use the `GIT_DIR`/`GIT_COMMON`/`WORKTREE_PATH` values captured in
Step 2, from before that directory change. A worktree that a native tool
entered is the exception: do not `cd` out or run `git -C "$MAIN_ROOT"`;
leave via the native exit tool.

**If `GIT_DIR == GIT_COMMON`:** Normal repo, no worktree to clean up. Done.

**If `WORKTREE_PATH` is under `.worktrees/` or `worktrees/`:** Superpowers
created this worktree — we own cleanup:

```bash
git -C "$MAIN_ROOT" worktree remove "$WORKTREE_PATH"
git -C "$MAIN_ROOT" worktree prune  # Self-healing: clean up any stale registrations
# Preservation-safe worker slot cleanup (preserves dirty/unmerged slots by default; integrate_branch land also cleans merged orphans):
python3 "$MAIN_ROOT"/skills/dev-implementation/resources/scripts/manage_worker_pool.py cleanup --epic-dir <epic_dir> --epic-slug <epic_slug> --stale-only
```

**If removal is refused** (`contains modified or untracked files`): the
worktree holds files that exist nowhere else — uncommitted plans, notes,
or scratch work. Never `--force` on your own initiative. Show your human
partner what is at stake and ask:

```bash
git -C "$WORKTREE_PATH" status --porcelain -uall
```

```text
Worktree removal refused — these files were never committed:

<file list>

1. Commit them to <branch> before cleanup
2. Move them into <main repo root>
3. Delete them (unrecoverable)

Which?
```

Carry out the choice, then remove the worktree.

**Otherwise:** The host environment owns this workspace — leave it in
place. If your platform provides a workspace-exit tool, use it.

## Quick Reference

| Option | Rebase onto base | Land | Push | Keep Worktree | Cleanup Branch |
|--------|------------------|------|------|---------------|----------------|
| 1. Merge locally | yes | yes | - | - | yes |
| 2. Create PR | yes, unless already pushed | - | yes | yes | - |
| 3. Keep as-is | - | - | - | yes | - |
| Discard (explicit request only) | - | - | - | - | yes (force) |

## Common Rationalizations

| Excuse | Reality |
|--------|---------|
| "Tests passed earlier this session" | Run the suite on the tree you are about to integrate. A green run only proves the tree it ran on. |
| "They obviously want it merged" | Integration is your human partner's decision. Present the menu and wait. |
| "They seem done with this feature — I'll offer to discard it" | The menu is complete as written. Discard happens only when your human partner asks for it in so many words. |
| "'Yeah, get rid of it' counts as confirmation" | Only the typed word `discard` authorizes deletion. |
| "The PR is up, so the worktree is clutter now" | PR feedback gets fixed in that worktree. It stays until the work lands. |
| "This other worktree looks stale — I'll clean it too" | Clean up only worktrees under `.worktrees/` or `worktrees/`. Everything else belongs to the host. |
| "Removal refused — `--force` is just finishing the cleanup" | The refusal means files exist only in that worktree. `--force` destroys them permanently. Show your human partner and ask. |
| "The red verification after the rebase is probably flaky" | A red result stops everything. The branch and worktree stay put, and the base stays untouched, while you investigate. |
| "The base branch is obviously main" | Confirm the fork point or ask. Merging into the wrong base is expensive to undo. |
| "The push was rejected — force-push will fix it" | A rejected push means the remote moved. Investigate; force-push only on your human partner's explicit request. |
| "The rebase was clean, so tests are unnecessary" | Semantic conflicts produce no textual conflict. Tier `clean` still runs the full suite. |
| "The base just moved; merge now and test later" | `land` refuses. Go back to preflight. |
| "A plain `git merge` on the base is quicker" | That resolves conflicts on the base and tests afterwards — the failure this flow exists to prevent. It also skips the Pre-Finish Hook, so the epic stays "almost done" on the tasks dashboard; the command guard refuses such a merge into the base. Use `land`. |
| "This conflict is only mechanical" | If it touches logic, it is semantic. Stop and ask. |
| "Take `--ours` to keep my change" | During a rebase `--ours` is the base. Read the playbook. |

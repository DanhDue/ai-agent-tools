---
name: using-git-worktrees
description: Use when starting feature work that needs isolation from current workspace or before executing implementation plans - ensures an isolated workspace exists via native tools or git worktree fallback
---

# Using Git Worktrees

## Overview

Ensure work happens in an isolated workspace. Prefer your platform's native worktree tools. Fall back to manual git worktrees only when no native tool is available.

**Core principle:** Detect existing isolation first. Then use native tools. Then fall back to git. Never fight the harness.

**Announce at start:** "I'm using the using-git-worktrees skill to set up an isolated workspace."

## Step 0: Detect Existing Isolation

**Before creating anything, check if you are already in an isolated workspace.**

```bash
GIT_DIR=$(cd "$(git rev-parse --git-dir)" 2>/dev/null && pwd -P)
GIT_COMMON=$(cd "$(git rev-parse --git-common-dir)" 2>/dev/null && pwd -P)
BRANCH=$(git branch --show-current)
```

**Submodule guard:** `GIT_DIR != GIT_COMMON` is also true inside git submodules. Before concluding "already in a worktree," verify you are not in a submodule:

```bash
# If this returns a path, you're in a submodule, not a worktree — treat as normal repo
git rev-parse --show-superproject-working-tree 2>/dev/null
```

**If `GIT_DIR != GIT_COMMON` (and not a submodule):** You are already in a linked worktree. Skip to Step 2 (Project Setup). Do NOT create another worktree.

Report with 3-layer branch state (separately naming base branch, current feature/epic branch, and worktree path/cleanliness):
- On a branch: "Already in isolated workspace at `<path>` on branch `<name>` (base: `<base>`)."
- Detached HEAD: "Already in isolated workspace at `<path>` (detached HEAD, externally managed). Branch creation needed at finish time."

**If `GIT_DIR == GIT_COMMON` (or in a submodule):** You are in a normal repo checkout.

Has the user already indicated their worktree preference in your instructions? If not, ask for consent before creating a worktree:

> "Would you like me to set up an isolated worktree? It protects your current branch from changes."

Honor any existing declared preference without asking. If the user declines consent, work in place and skip to Step 2.

## Step 1: Create Isolated Workspace

**You have two mechanisms. Try them in this order.**

### 1a. Native Worktree Tools (preferred)

The user has asked for an isolated workspace (Step 0 consent). Do you already have a way to create a worktree? It might be a tool with a name like `EnterWorktree`, `WorktreeCreate`, a `/worktree` command, or a `--worktree` flag. If you do, use it and skip to Step 2.

Native tools handle directory placement, branch creation, and cleanup automatically. Using `git worktree add` when you have a native tool creates phantom state your harness can't see or manage.

**Unpushed base commits:** a native tool may branch from `origin/<base>` and silently drop local-only commits. Before delegating branch creation, run `git rev-list --count origin/<base>..<base>`. When the count is not `0` and the work needs those commits, run `git worktree add <path> -b <branch> <base>` from the local ref and enter `<path>` through the native tool's existing-path mode. Setting `worktree.baseRef` so the tool branches from the local ref is the alternative.

**Exit:** a worktree entered through a native tool is left through that same native tool. Do not `cd` out and remove it with `git -C`.

Only proceed to Step 1b if you have no native worktree tool available.

### 1b. Git Worktree Fallback

**Only use this if Step 1a does not apply** — you have no native worktree tool available. Create a worktree manually using git.

#### Directory Selection

Follow this priority order. Explicit user preference always beats observed filesystem state.

1. **Check your instructions for a declared worktree directory preference.** If the user has already specified one, use it without asking.

2. **Check for an existing project-local worktree directory:**
   ```bash
   ls -d .worktrees 2>/dev/null     # Preferred (hidden)
   ls -d worktrees 2>/dev/null      # Alternative
   ```
   If found, use it. If both exist, `.worktrees` wins.

3. **If there is no other guidance available**, default to `.worktrees/` at the project root.

#### Safety Verification (project-local directories only)

**MUST verify directory is ignored before creating worktree:**

```bash
git check-ignore -q .worktrees 2>/dev/null || git check-ignore -q worktrees 2>/dev/null
```

**If NOT ignored:** Add to .gitignore, commit the change, then proceed.

**Why critical:** Prevents accidentally committing worktree contents to repository.

#### Create the Worktree

```bash
# Determine path based on chosen location
path="$LOCATION/$BRANCH_NAME"

git worktree add "$path" -b "$BRANCH_NAME"
cd "$path"
```

**Sandbox fallback:** If `git worktree add` fails with a permission error (sandbox denial), tell the user the sandbox blocked worktree creation and you're working in the current directory instead. Then run setup and baseline tests in place.

## Step 2: Project Setup & IDE Window Synchronization

Run the kit's worktree bootstrapper first when available — it handles Python (`uv sync`, `poetry`, `pip`, or `.agents/quality/python-quality.json` `"bootstrap"`), Rust (`cargo check --workspace`), Web (`pnpm`/`npm`), Mobile (`secureFiles/` + `melos bootstrap` + seeding gitignored generated outputs such as `.g.dart`/`.freezed.dart` when present), copies gitignored `.env` files, and automatically configures `.vscode/settings.json` with the repository's color signature and epic window title:

```bash
bash "${CLAUDE_PLUGIN_ROOT:-$(dirname "$(command -v d3nexus 2>/dev/null)")/..}/skills/dev-implementation/resources/scripts/bootstrap_worktree.sh" "$path"
```

Bootstrapping a mobile or native build that depends on an untracked optional library: read [Optional Native Library in Device Builds](../dev-implementation/references/ui-and-test-lessons.md#optional-native-library-in-device-builds).

If running standalone without `bootstrap_worktree.sh`, auto-detect and run appropriate setup:

```bash
# Node.js
if [ -f pnpm-lock.yaml ] && command -v pnpm &>/dev/null; then pnpm install; elif [ -f package.json ]; then npm install; fi

# Rust
if [ -f Cargo.toml ]; then cargo check --workspace; fi

# Python (prefer uv when uv.lock or uv CLI is present; bootstrap_worktree.sh passes --all-extras when declared)
if [ -f pyproject.toml ] && command -v uv &>/dev/null; then uv sync; elif [ -f poetry.lock ] && command -v poetry &>/dev/null; then poetry install; elif [ -f requirements.txt ]; then pip install -r requirements.txt; fi

# Go
if [ -f go.mod ]; then go mod download; fi

# Copy gitignored local .env if present in main checkout
REPO_ROOT="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
for f in .env .env.local; do [ -f "$REPO_ROOT/$f" ] && [ ! -f "$f" ] && cp "$REPO_ROOT/$f" "$f"; done
```

**Shared `.venv` Symlink Isolation (Python) & Compiled Build-Cache Hygiene (Rust/Mobile):** Kit runners inject isolation automatically through `build_isolated_python_env()` whenever a linked worktree shares a `.venv`. For commands run by hand outside kit runners, launch them through `_worktree_storage.py exec --worktree <path> -- <cmd>`, because exporting `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` alone loads no isolation shim and cannot block parent-only modules (even though it keeps `uv run` from pruning shared extras). For Rust worktrees that share a `CARGO_TARGET_DIR`, run `cargo clean -p <crate>` after removing a scratch worktree or switching feature flags so stale compiled artifacts cannot shadow current sources. After bootstrapping codegen-heavy repositories (Flutter/Dart, Android, iOS), confirm baseline analyzer parity matches the base checkout before Task 1 begins. Run `d3nexus worktree-gc` (`--dry-run` default, `--prune-caches`, `--apply`) to inspect and reclaim ghost, merged, and cache space; `.worktrees/*` symlinks are reported as `BRIDGE_SYMLINK_PROTECTED` and never touched. Because APFS CoW-cloned caches retain shared disk blocks until deleted across all clones, pass repeatable `--prune-cache-dir <name>` (e.g., `d3nexus worktree-gc --prune-caches --prune-cache-dir target`) to prune a regenerable cache directory across the primary checkout plus idle and inactive worktrees while preserving active `working`/`review` slots and locked caches. On macOS, `d3nexus worktree-gc` reports orphaned `.worktrees/*` Xcode `DerivedData` directories in `--dry-run` and reaps them automatically under `--apply --prune-caches` after removing merged or ghost worktrees (leaving active checkouts, sibling repos, and `ModuleCache.noindex` intact).

## Step 3: Verify Clean Baseline

Run tests to ensure workspace starts clean:

```bash
# Use project-appropriate command
npm test / cargo test / pytest / go test ./...
```

**If tests fail:** Report failures, ask whether to proceed or investigate.

**If tests pass:** Report ready.

### Report

```text
Worktree ready at <full-path>
Tests passing (<N> tests, 0 failures)
Ready to implement <feature-name>
```

## Quick Reference

| Situation | Action |
|-----------|--------|
| Already in linked worktree | Skip creation (Step 0) |
| In a submodule | Treat as normal repo (Step 0 guard) |
| Native worktree tool available | Use it (Step 1a) |
| No native tool | Git worktree fallback (Step 1b) |
| `.worktrees/` exists | Use it (verify ignored) |
| `worktrees/` exists | Use it (verify ignored) |
| Both exist | Use `.worktrees/` |
| Neither exists | Check instruction file, then default `.worktrees/` |
| Directory not ignored | Add to .gitignore + commit |
| Permission error on create | Sandbox fallback, work in place |
| Tests fail during baseline | Report failures + ask |
| No package.json/Cargo.toml | Skip dependency install |

## Common Rationalizations

| Excuse | Reality |
|--------|---------|
| "I'm obviously not in a worktree — no need to check" | Run Step 0. Harness-created isolation and submodules both fool eyeballing; the detection commands settle it. |
| "`git worktree add` is quicker than hunting for a native tool" | A native tool (e.g. `EnterWorktree`) owns placement, branching, and cleanup. Bypassing it is the #1 mistake — it creates phantom state your harness can't see or manage. |
| "The worktree directory is surely ignored already" | Run `git check-ignore`. An unignored worktree directory commits the whole tree into the repo. |
| "Any directory name works" | Explicit instructions beat an existing project-local directory, which beats the `.worktrees/` default. |
| "The workspace is fresh — baseline tests can wait" | A dirty baseline makes every later failure ambiguous. Run the tests now; proceeding past failures is your human partner's call. |

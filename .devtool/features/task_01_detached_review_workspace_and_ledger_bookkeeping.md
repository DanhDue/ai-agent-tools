---
id: "task_01_detached_review_workspace_and_ledger_bookkeeping"
status: "todo"
priority: "high"
assignee: null
epic: "external_review_isolation_and_failover"
dueDate: null
created: "2026-12-17T11:35:00+07:00"
modified: "2026-12-17T11:35:00+07:00"
completedAt: null
labels: ["architecture", "concurrency", "feature"]
order: "a01"
review_tier: "full"
---

# Task 01: Add Detached Review Worktree Helpers and Monotonic GATE_LEDGER Bookkeeping Symmetry

Epic: [external_review_isolation_and_failover](../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)

## Requirement Analysis

External review runs currently execute directly inside the caller's checkout (`Obs 2139, 2143, 2166, 2378`), and freshly stamped `.devtool/GATE_LEDGER.md` table rows block `/principal-review` and `@quality_check` (`Obs 2355`). Extend `skills/dev-implementation/resources/scripts/proof_workspace.py` with a PID-salted `review_worktree()` context manager (`<primary>/.worktrees/<safe_name>-review-<pid>`) and a fast `< 0.5s` `reset_detached_worktree()` helper while preserving `proof_worktree()`'s exact path and cache-seeding spy contract. In parallel, add `is_append_only_gate_ledger_change(root)` in `scripts/_bookkeeping_paths.py` validating monotonic append-only Markdown table rows across both transitions `HEAD -> INDEX` and `INDEX -> WORKTREE` (rejecting conflict entries, deleted/edited prior rows staged in `INDEX`, and non-table prose), and wire it into `skills/quality_check/resources/scripts/verify_polyglot_registry.py:_check_clean_working_tree()`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/proof_workspace.py`
- `scripts/_bookkeeping_paths.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_erif_worktree_and_bookkeeping_integration.py` (new)

Read-only context:
- `.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md`
- `.devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md`
- `tests/test_vint_proof_workspace_integration.py`
- `tests/test_bookkeeping_paths.py`
- `tests/test_vlh_review_dirty_check_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Reuse `proof_workspace.py`'s existing `AMBIENT_GIT` stripping, `_worktree_storage.check_disk_budget`, and `finally:` `git worktree remove --force` + `shutil.rmtree` + `git worktree prune` sequence so concurrent reviews never collide across PIDs.
- Validate `HEAD -> INDEX` (`git show HEAD:.devtool/GATE_LEDGER.md` vs `git show :.devtool/GATE_LEDGER.md`) separately from `INDEX -> WORKTREE` so a destructive edit staged via `git add` cannot be masked by appending a valid row in the working tree.
- Include the epic's live-store `tmp_path` sentinel (`ERIF-HP-01`) proving zero writes escape `tmp_path` into the checkout's `.devtool/state/` or simulated host `REAL_HOME`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/proof_workspace.py` (`132` lines): `_git` (`L70-L78`), `_replace_stale` (`L90-L97`), `_seed_caches` (`L99-L108`), `proof_worktree` (`L110-L132`), and new `review_worktree` + `reset_detached_worktree`.
  - `scripts/_bookkeeping_paths.py` (`85` lines): `is_bookkeeping_path` (`L39-L47`), `is_title_only_settings_change` (`L71-L85`), and new `GATE_LEDGER_REL_PATH` + `_is_valid_ledger_append` + `is_append_only_gate_ledger_change`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`3074` lines): `_is_clean_check_exempt` and `_check_clean_working_tree` (`L1183-L1243`).
- **Downstream Callers**: `tests/test_vint_proof_workspace_integration.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vlh_review_dirty_check_integration.py`, `tests/test_gfhs_vscode_settings_guard.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `review_worktree`, `reset_detached_worktree`, `_is_valid_ledger_append`, and `is_append_only_gate_ledger_change`.

### BDD SCENARIOS

Covers: ERIF-HP-01, ERIF-HP-02, ERIF-EC-01, ERIF-FR-01

```gherkin
Scenario: [ERIF-HP-01] [Tier C - Integration] review_worktree creates a PID-salted detached worktree and reset_detached_worktree cleans dirtiness without escaping tmp_path
Given a temporary git repository at HEAD commit "<sha>" with an untracked cache directory ".venv" when "seed_caches=True" and a snapshot of the live checkout ".devtool/state/" and simulated "REAL_HOME" directory
When "proof_workspace.review_worktree(repo, 'demo/epic', sha='<sha>', seed_caches=True)" enters, a rogue file ":memory:/scratch.txt" and tracked-file edit are written inside "ws.path", "proof_workspace.reset_detached_worktree(ws.path, ws.cache_mounts)" runs, and the context manager exits
Then inside the context "ws.path.name" equals "demo-epic-review-<pid>" under "<repo>/.worktrees/", "ws.head" equals "<sha>", and "reset_detached_worktree" restores clean "git status --porcelain -uall" while keeping the seeded ".venv" symlink intact
And after exit "ws.path" no longer exists on disk, "<repo>" has zero untracked or modified files, and the live checkout ".devtool/state/" and simulated "REAL_HOME" snapshot remain byte-identical

Scenario: [ERIF-HP-02] [Tier C - Integration] Monotonic append-only .devtool/GATE_LEDGER.md table rows pass both _bookkeeping_paths and verify_polyglot_registry clean-tree checks
Given a temporary git repository with a committed ".devtool/GATE_LEDGER.md" Markdown table header and one existing Gate 1 row
When a new valid "| 2026-12-17T11:30:00Z | demo_epic | 2 | <sha> | user | Approved |" row is appended to ".devtool/GATE_LEDGER.md" (both unstaged and partially staged with a second valid row appended in the working tree)
Then "_bookkeeping_paths.is_append_only_gate_ledger_change(repo)" returns True in both states
And "verify_polyglot_registry._check_clean_working_tree(repo)" returns "status" equal to "PASS" with zero blocking dirty files

Scenario: [ERIF-EC-01] [Tier C - Integration] Partially staged GATE_LEDGER.md mutation in git index is rejected even when working tree appends a valid row
Given a temporary git repository with a committed ".devtool/GATE_LEDGER.md" containing a Gate 1 row
When the Gate 1 row is edited or deleted and staged via "git add .devtool/GATE_LEDGER.md", and a new valid Gate 2 table row is subsequently appended to the unstaged working-tree ".devtool/GATE_LEDGER.md"
Then "_bookkeeping_paths.is_append_only_gate_ledger_change(repo)" returns False
And "verify_polyglot_registry._check_clean_working_tree(repo)" returns "status" equal to "FAIL" naming ".devtool/GATE_LEDGER.md"

Scenario: [ERIF-FR-01] [Tier C - Integration] review_worktree fails closed with ProofBlocked on disk budget breach without leaving partial worktree directories
Given a temporary git repository where "_worktree_storage.check_disk_budget" reports "status" equal to "BLOCK"
When "proof_workspace.review_worktree(repo, 'low_disk_epic')" is entered (and when "run_external_review.py" encounters "ProofBlocked('disk budget')")
Then "review_worktree" raises "ProofBlocked('disk budget')" without creating any "<repo>/.worktrees/low_disk_epic-review-*" directory, and "run_external_review.py" exits with code 2 printing a clear disk-budget error to stderr
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_worktree_and_bookkeeping_integration.py::test_erif_hp_01_review_worktree_lifecycle_reset_and_live_store_sentinel` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_worktree_and_bookkeeping_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_workspace_integration.py tests/test_bookkeeping_paths.py tests/test_vlh_review_dirty_check_integration.py tests/test_gfhs_vscode_settings_guard.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/proof_workspace.py scripts/_bookkeeping_paths.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_erif_worktree_and_bookkeeping_integration.py && ruff format --check skills/dev-implementation/resources/scripts/proof_workspace.py scripts/_bookkeeping_paths.py tests/test_erif_worktree_and_bookkeeping_integration.py && mypy skills/dev-implementation/resources/scripts/proof_workspace.py scripts/_bookkeeping_paths.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_erif_worktree_and_bookkeeping_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/erif-task-01.xml tests/test_erif_worktree_and_bookkeeping_integration.py` | exit 0; results build/test-results/erif-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/proof_workspace.py`, `L70-L132`)**:
  - Keep `proof_worktree(source_wt: Path, name: str) -> Iterator[ProofWorkspace]` intact (`path = primary / ".worktrees" / f"{name}-proof"`, `mounts = _seed_caches(source_wt, path)` calling `manage_worker_pool.link_shared_caches`) so `tests/test_vint_proof_workspace_integration.py` stays 100% green.
  - Add `review_worktree(source_wt: Path, name: str, *, sha: str | None = None, seed_caches: bool = False) -> Iterator[ProofWorkspace]`:
    - Sanitize `safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "review"`.
    - Resolve `primary = _primary_root(source_wt)` and `target_sha = (sha or _git(source_wt, "rev-parse", "--verify", "HEAD").stdout).strip()`.
    - Check `_storage_module().check_disk_budget(primary)` -> raise `ProofBlocked("disk budget")` if `status == "BLOCK"`.
    - Create `path = primary / ".worktrees" / f"{safe_name}-review-{os.getpid()}"` (`_replace_stale(primary, path)`, `path.parent.mkdir(parents=True, exist_ok=True)`, `_git(primary, "worktree", "add", "--detach", str(path), target_sha)`), link caches only if `seed_caches=True`, yield `ProofWorkspace(path, primary, target_sha, mounts)`, and clean up in `finally:` (`git worktree remove --force`, `shutil.rmtree(path, ignore_errors=True)`, `git worktree prune`).
  - Add `reset_detached_worktree(wt_path: Path, cache_mounts: tuple[str, ...] = ()) -> None`:
    - Run `_git(wt_path, "checkout", "--force", "--", ".")`, build `exclude_args = [arg for mount in cache_mounts for arg in ("-e", mount)]`, and run `_git(wt_path, "clean", "-ffd", *exclude_args)`.
- **Source (`scripts/_bookkeeping_paths.py`, `L15-L85`)**:
  - Define `GATE_LEDGER_REL_PATH = ".devtool/GATE_LEDGER.md"` and `_GATE_LEDGER_ROW_RE = re.compile(r"^\|[^|\n]+(?:\|[^|\n]*)+\|\s*$")`.
  - Add `_is_valid_ledger_append(base_text: str, next_text: str) -> tuple[bool, bool]`:
    - If `next_text == base_text`: return `(True, False)`.
    - If `base_text == ""`: verify every non-empty line in `next_text` is either a valid Markdown heading/table header/separator (`^#\s+`, `^\|`), with at least one `|` table line, returning `(True, True)` if valid else `(False, False)`.
    - Normalize `norm_base = base_text if base_text.endswith("\n") else base_text + "\n"`. If `not next_text.startswith(norm_base)`: return `(False, False)`.
    - Slice `tail = next_text[len(norm_base):]`; extract `lines = [ln for ln in tail.splitlines() if ln.strip()]`. If `not lines` or any `not _GATE_LEDGER_ROW_RE.match(ln)` or any separator-only row after data: return `(False, bool(lines))` -> `(False, False)`; otherwise return `(True, True)`.
  - Add `is_append_only_gate_ledger_change(root: Path) -> bool`:
    - Strip `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` in git subprocess env.
    - Return `False` if `<root>/.devtool/GATE_LEDGER.md` does not exist on disk or if `git -C <root> ls-files -u -- .devtool/GATE_LEDGER.md` exits non-zero or prints non-empty conflict lines.
    - Read `head_text` via `git -C <root> show HEAD:.devtool/GATE_LEDGER.md` (`""` when missing in `HEAD`), `index_text` via `git -C <root> show :.devtool/GATE_LEDGER.md` (`head_text` when unindexed), and `worktree_text` from `<root>/.devtool/GATE_LEDGER.md` (returning `False` on `UnicodeDecodeError` or `OSError`).
    - Evaluate `(ok1, app1) = _is_valid_ledger_append(head_text, index_text)` and `(ok2, app2) = _is_valid_ledger_append(index_text, worktree_text)`; return `bool(ok1 and ok2 and (app1 or app2))`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `L1183-L1243`)**:
  - In `_check_clean_working_tree()`, exempt `.devtool/GATE_LEDGER.md` if and only if `_bookkeeping_paths.is_append_only_gate_ledger_change(repo_root)` returns `True` (mirroring the `is_title_only_settings_change(repo_root)` check right beside it; `run_external_review.py:blocking_changes()` will consume the exact same predicate in `task_03`).

## Definition of Done

- [ ] `review_worktree()` creates and cleans up `<primary>/.worktrees/<safe_name>-review-<pid>`, `reset_detached_worktree()` resets modified/untracked files while preserving `cache_mounts`, and `ProofBlocked("disk budget")` fails closed without creating a worktree (V2)
- [ ] `is_append_only_gate_ledger_change()` validates monotonic table-row appends across `HEAD -> INDEX -> WORKTREE`, rejecting index mutations, unmerged conflicts, and prose edits, and `verify_polyglot_registry._check_clean_working_tree()` honors it symmetrically (V2)
- [ ] Existing `proof_workspace`, `_bookkeeping_paths`, and dirty-check regression suites pass without regressions (V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/erif-task-01.xml` (V5)

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [external_review_isolation_and_failover.md](../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/proof_workspace.py`, `scripts/_bookkeeping_paths.py`, and `skills/quality_check/resources/scripts/verify_polyglot_registry.py`; delete `tests/test_erif_worktree_and_bookkeeping_integration.py`.

# External Review Detached Worktree Isolation, OAuth Failover, and Parser Hardening High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `external_review_isolation_and_failover`
- **Status**: In Progress
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.47.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [External Review Detached Worktree Isolation, OAuth Failover, and Parser Hardening](2026-12-17-external-review-isolation-and-failover-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Under `ADR 0002`, `skills/dev-implementation/resources/scripts/run_external_review.py` serves as the load-bearing Stage 2 (`/principal-review`) and Stage 3 (`/cross-model-review`) Red-Team and contract gate across all `d3nexus`-managed repositories. Sixteen active field observations (`#0050`, `#2138`, `#2139`, `#2143`, `#2166`, `#2167`, `#2259`, `#2264`, `#2273`, `#2306`, `#2335`, `#2336`, `#2342`, `#2355`, `#2367`, `#2378`) expose five recurring operational defects:

1. **Shared-checkout fragility, signal/process leaks, and 15-minute startup hangs (`Obs 2139, 2143, 2166, 2355, 2378`)**: Spawning reviewer CLIs directly in `cwd=root` causes concurrent commits on `root` to discard completed 20-minute review rounds as `tree_modified`, aborts `--auto-quota` rotation when `agy` creates `:memory:/` in `cwd`, leaks detached worktrees or `agy` pool leases on `SIGTERM`/`SIGHUP` (or leaves orphaned `PPID = 1` grandchildren when wrapper processes exit early), blocks `/principal-review` on freshly stamped `.devtool/GATE_LEDGER.md` rows without naming dirty files, and waits `900s` per wedged profile with `live_log_path=None`.
2. **Masked OAuth `401/403` expiry and post-pytest quota exhaustion (`Obs 2335, 2336, 2367, 2167`)**: `scripts/agy_quota.py` (`fetch_claude_quota`, `fetch_codex_quota`) catches `HTTPError(401/403)` inside `except Exception:` and falls back to cached `ACTIVE` utilization; `_AUTH_PATTERNS` misses `"Failed to authenticate: OAuth session expired and could not be refreshed"` and structured `AGY_ERROR:` banners; and `run_external_review.py` runs multi-minute HLD test suites *before* checking whether any `(provider, profile)` candidate is eligible (omitting quota reset times on `exit 3`).
3. **False `AUTO_PASS_CLEAN` on empty `base == HEAD` diffs and rigid 2-round walls after redesigns (`Obs 2138, 2166, 2306`)**: Committing epic artefacts directly onto `main` yields `base_sha == sha` and allows scope-disclaiming `"Verdict: PASS"` prose to pass Gate 2 unreviewed, while substantively revised epics lack a `--new-revision` archive epoch compatible with downstream round scanners.
4. **Ephemeral `--doc`/ad-hoc data loss, dropped `--developer-note`, and `agy --mode plan` shell denials (`Obs 2259, 2273`)**: Standalone `--doc` and ad-hoc code reviews discard raw outputs and triage reports instead of persisting them under `build/reviews/`, `--developer-note` is dropped outside `run_principal()`, and `agy --sandbox --mode plan` receives shell-probe mandates that its plan sandbox denies.
5. **Unbracketed inline finding drops and unvalidated pre-check `Needs:` environments (`Obs 0050, 2167, 2264, 2342`)**: `parse_findings()` misses unbracketed `Severity <file>:<loc> — <problem>` lines, and `collect_facts()` runs HLD integration suites without constructing `effective_env` (`os.environ` + `kit_env`), disclosing inherited DB/port env vars, or validating non-`C2` task `Verification` `Needs:` variables against `effective_env`.

## Goals and Non-Goals

### Goals

1. **Detached `review_worktree` Isolation, `SIGTERM`/`SIGHUP` + `PGID` `SIGKILL` Hygiene & Provider-Aware `startup_idle_timeout` (`Obs 2139, 2143, 2166, 2378`)**: Execute external CLI review candidates inside `<primary>/.worktrees/<safe_name>-review-<pid>` at `candidate_sha`, wrap `_run_with_candidate_exhaustion()` in `_review_signal_teardown_guard` (`SIGTERM`/`SIGHUP` -> `SystemExit(128 + signum)`), escalate `_terminate_process_group()` to `os.killpg(pgid, signal.SIGKILL)` whenever `process.poll() is None` or `os.killpg(pgid, 0)` shows surviving group members, stream to `build/reviews/*.live.log`, enforce `startup_idle_timeout` (`180.0s` default; strict pipe-byte check for `codex`/`kiro` vs pipe-byte + `try/except`-guarded `ps`/`mtime_ns` `liveness_probe` for buffered `claude`/`agy`), and reset-plus-rotate on `tree_modified` under `--auto-quota` while keeping single-CLI `exit 2` fail-closed.
2. **Symmetric `GATE_LEDGER.md` Bookkeeping & Dirty-Path Disclosure (`Obs 2355`)**: Add `is_append_only_gate_ledger_change(root)` in `scripts/_bookkeeping_paths.py` validating monotonic table-row appends across `HEAD -> INDEX -> WORKTREE`, wire it into `run_external_review.py:blocking_changes()` and `verify_polyglot_registry.py:_check_clean_working_tree()`, and print every blocking dirty path under `"commit or stash your changes before a review:"`.
3. **OAuth `401/403` -> `NEED_LOGIN`, `AGY_ERROR` Stream Failover, Fast Preflight & Quota Reset Hints (`Obs 2335, 2336, 2367, 2167`)**: Catch `HTTPError` `401/403` explicitly in `fetch_claude_quota()` and `fetch_codex_quota()` to return `status="NEED_LOGIN"` (`isLive=False`), expand `_AUTH_PATTERNS`/`_QUOTA_PATTERNS`/`_MODEL_UNAVAILABLE_PATTERNS`/`AGY_ERROR` banner classification (plus `persona_config._MODEL_FAILURE_PATTERNS`), run `_preflight_has_eligible_candidate()` before `check_epic_readiness.py` and `collect_facts()`, and append `resets=<time> (<countdown>)` strictly to `"quota: ..."` skip lines.
4. **Principal Auto-Base Derivation, Scope-Disclaimer Guard & `--new-revision` Archival (`Obs 2138, 2166, 2306`)**: Auto-derive `effective_base_sha` from the parent of the first commit touching `.devtool/epic/<epic_dir>/` when `base_sha == sha` on `--kind principal` (with root-commit fallback), reject scope-disclaiming empty-diff `PASS` prose via `_SCOPE_DISCLAIMER_RE`, and implement `--new-revision` (`## Superseded Rounds` above `## Round 1` with `### Revision <K> — Round <M>`, `K = max(existing_revs, default=0) + 1`) alongside `_SYSTEM_LEVEL2_HEADING_RE` slice closing in `rounds_in()` and `lifecycle_runner.py`.
5. **Ad-Hoc/`--doc` Persistence, `--developer-note` Parity, `agy --mode plan` Hygiene, `FINDING_UNBRACKETED`, `effective_env` `Needs:` Check & Section `"53"` (`Obs 0050, 2167, 2259, 2264, 2273, 2342`)**: Save `.raw.log` and `.md` under `build/reviews/` for `--doc` and ad-hoc reviews, thread `--developer-note` across all 5 entry points, qualify `## Mandatory Dynamic Probing Rule` and `--effort` for `agy`, add `FINDING_UNBRACKETED` + `delta_round_context()` format reminder, validate non-`C2`/non-`live` task `Needs:` against `effective_env` (`os.environ` + `kit_env`) with redacted DB/port disclosure in `collect_facts()`, update review/implementation skill docs, and register Section `"53"` in `scripts/verify.sh`.

### Non-Goals

- Modifying `scripts/persona_config.py:build_dispatch_argv()`, `scripts/agy_dispatch.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, or `scripts/full_auto_mode.py` (reserved strictly for Sub-Epic C1b `dispatch_supervision_pool_and_full_auto_safety`).
- Replacing external provider CLIs (`claude`, `codex`, `kiro`, `agy`, `ollama`) with direct HTTP model clients.
- Changing `MAX_REVIEW_ROUNDS = 2` or weakening load-bearing cross-family fail-closed `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`) semantics.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Workspace & Bookkeeping (task_01)"]
        PW["proof_workspace.py: review_worktree(<slug>-review-<pid>) & reset_detached_worktree"]
        BP["_bookkeeping_paths.py: is_append_only_gate_ledger_change (HEAD -> INDEX -> WORKTREE)"]
        VPR["verify_polyglot_registry.py: _check_clean_working_tree symmetry"]
        BP --> VPR
    end

    subgraph W1B["Wave 1B: OAuth 401/403 & Failure Patterns (task_02)"]
        AQ["agy_quota.py: fetch_claude_quota & fetch_codex_quota HTTPError 401/403 -> NEED_LOGIN"]
        PC["persona_config.py: _MODEL_FAILURE_PATTERNS OAuth expiry patterns"]
    end

    subgraph W2["Wave 2: Detached Runner, Single-Flight Lock, Signals, Startup Supervision & Preflight (task_03)"]
        PRE["run_external_review.py: dirty-file list, per-target flock, pool-lease read-only preflight, _format_quota_reset_hint, AGY_ERROR"]
        SIG["run_external_review.py: _review_signal_teardown_guard (SIGTERM/SIGHUP), outer lease try/finally & _terminate_process_group (pgid SIGKILL)"]
        EXEC["run_external_review.py: pinned review_worktree prechecks + exec_cwd, --auto-quota tree_modified reset(sha)/rotate, live_log_path, invocation-scoped startup_idle_timeout"]
        PRE --> SIG --> EXEC
    end

    subgraph W3["Wave 3: Principal Auto-Base, Scope Guard & Fence-Aware Revision Epoch (task_04)"]
        BASE["run_external_review.py: _derive_epic_parent_base (ContractError-safe) & _SCOPE_DISCLAIMER_RE"]
        REV["run_external_review.py + critic_review.py + lifecycle_runner.py + check_tasks.py: --new-revision (K = max + 1) & fence-aware _SYSTEM_LEVEL2_HEADING_RE"]
    end

    subgraph W4["Wave 4: Ad-Hoc Artifacts, Prompts, Parser, effective_env Needs & Section 53 (task_05)"]
        ADHOC["run_external_review.py: build/reviews/*.{md,raw.log}, 5-path --developer-note, agy plan-mode/--effort"]
        PARSE["run_external_review.py: FINDING_UNBRACKETED, delta format reminder, collect_facts effective_env + task Needs"]
        DOCS["Prompt templates, review/impl SKILL.md docs & scripts/verify.sh Section 53"]
        ADHOC --> PARSE --> DOCS
    end

    PW --> EXEC
    BP --> PRE
    AQ --> PRE
    EXEC --> BASE
    BASE --> REV --> ADHOC
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Detached review worktree pathing, disk-budget check, or fast git reset between candidate attempts | `skills/dev-implementation/resources/scripts/proof_workspace.py` | `tests/test_erif_worktree_and_bookkeeping_integration.py`, `tests/test_vint_proof_workspace_integration.py` |
| Monotonic append-only `.devtool/GATE_LEDGER.md` clean-tree exemption across `HEAD -> INDEX -> WORKTREE` | `scripts/_bookkeeping_paths.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/dev-implementation/resources/scripts/run_external_review.py` | `tests/test_erif_worktree_and_bookkeeping_integration.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vlh_review_dirty_check_integration.py` |
| Claude or Codex OAuth `401/403` -> `NEED_LOGIN` quota preflight vs offline cache fallback | `scripts/agy_quota.py`, `scripts/persona_config.py` | `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_claude_quota.py` |
| `SIGTERM`/`SIGHUP` teardown, `PGID` `SIGKILL`, `startup_idle_timeout` (`liveness_probe`), fast candidate preflight, or quota reset hints | `skills/dev-implementation/resources/scripts/run_external_review.py` | `tests/test_erif_runner_isolation_and_preflight_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_rpe_review_exhaustion.py` |
| `--kind principal` auto-base derivation, `_SCOPE_DISCLAIMER_RE`, `--new-revision`, or fence-aware `rounds_in()` slice boundaries | `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/resources/scripts/critic_review.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/check-tasks/resources/scripts/check_tasks.py` | `tests/test_erif_scope_and_revision_integration.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py` |
| Ad-hoc/`--doc` `build/reviews/` persistence, `--developer-note`, `agy --mode plan` prompts, `FINDING_UNBRACKETED`, `collect_facts()` `effective_env` `Needs:`, or Section `"53"` | `skills/dev-implementation/resources/scripts/run_external_review.py`, `skills/dev-implementation/references/external-review-prompt.md`, `skills/principal-review/references/principal-review-prompt.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-implementation/SKILL.md`, `scripts/verify.sh` | `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`, `bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Detached `review_worktree` & `GATE_LEDGER.md` Bookkeeping Symmetry (`proof_workspace.py`, `_bookkeeping_paths.py`, `verify_polyglot_registry.py`)

- **`proof_workspace.review_worktree(source_wt: Path, name: str, *, sha: str | None = None, seed_caches: bool = False) -> Iterator[ProofWorkspace]`**:
  - Sanitizes `name` (`re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "review"`), resolves `primary = Path(_git(source_wt, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent`, checks `_load_worktree_storage().check_disk_budget(primary).status == "BLOCK"` (`ProofBlocked("disk budget")`), guards `if path.exists(): _replace_stale(primary, path)`, creates `<primary>/.worktrees/<safe_name>-review-<os.getpid()>` detached at `target_sha = sha or _git(source_wt, "rev-parse", "HEAD")`, runs `(cache_seed, cache_mounts) = _seed_caches(source_wt, path) if seed_caches else ("cold", ())`, yields `ProofWorkspace(path, target_sha, cache_seed, cache_mounts)`, and unconditionally removes/prunes `<path>` in `finally:`.
  - Existing `proof_worktree(source_wt, name)` (`L110-L132`) preserves its exact `<primary>/.worktrees/<name>-proof` path and `manage_worker_pool.link_shared_caches` call pattern.
- **`proof_workspace.reset_detached_worktree(wt_path: Path, target_sha: str, cache_mounts: tuple[str, ...] = ()) -> None`**:
  - Runs `_git(wt_path, "reset", "--hard", target_sha)` (clearing staged index edits and resetting any rogue reviewer commits back to `target_sha`) and `_git(wt_path, "clean", "-ffd", *exclude_args)` (`-e <mount>` for `cache_mounts`), then asserts `_git(wt_path, "rev-parse", "HEAD") == target_sha` and clean `git status --porcelain -uall` (excluding `cache_mounts`).
- **`_bookkeeping_paths.is_append_only_gate_ledger_change(root: Path) -> bool`**:
  - Strips ambient `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` on all git subprocesses; returns `False` if `git -C <root> ls-files -u -- .devtool/GATE_LEDGER.md` is non-empty or `<root>/.devtool/GATE_LEDGER.md` is missing/deleted.
  - Reads `HEAD:.devtool/GATE_LEDGER.md` (empty string when untracked in `HEAD`), `:.devtool/GATE_LEDGER.md` (immediately returns `False` if `.devtool/GATE_LEDGER.md` exists in `HEAD` and `git show :.devtool/GATE_LEDGER.md` fails due to staged `git rm`; defaults to `""` only when absent in `HEAD` as well), and working-tree `.devtool/GATE_LEDGER.md`.
  - Validates monotonic table-row-only appends (`r"^\|[^|\n]+(?:\|[^|\n]*)+\|\s*$"`) across both `HEAD -> INDEX` and `INDEX -> WORKTREE`, returning `True` iff both transitions are valid and at least one transition appended rows.
  - Called symmetrically in `verify_polyglot_registry.py:_check_clean_working_tree()` (`L1183-L1243`) and `run_external_review.py:blocking_changes()` (`L1062-L1079`).

### 2. OAuth `401/403` -> `NEED_LOGIN` & Persona OAuth Failure Patterns (`agy_quota.py`, `persona_config.py`)

- **`scripts/agy_quota.py:fetch_claude_quota()` (`L3049-L3213`) & `fetch_codex_quota()` (`L3380-L3572`)**:
  - Catch `urllib.error.HTTPError as http_err:` ahead of generic `except Exception:`. When `http_err.code in (401, 403)`, set `status = "NEED_LOGIN"`, `isLive = False`, `remainingCountdown = "Phiên OAuth hết hạn (401/403)"` without falling back to cached `ACTIVE` utilization, while keeping `URLError`/timeout and `5xx`/`429` cache fallback intact.
- **`scripts/persona_config.py:_MODEL_FAILURE_PATTERNS` (`L131-L155`)**:
  - Add `"failed to authenticate"` and `"oauth session expired"` / `"oauth token expired"` patterns without touching `build_dispatch_argv()`.

### 3. Detached Runner Execution, Signal/`PGID` Supervision, `startup_idle_timeout` & Fast Preflight (`run_external_review.py`)

- **Canonical Per-Target Lock Across All Writers, Outer `_review_signal_teardown_guard`, Pre-Allocated Lease `owner_id` & `_terminate_process_group(process)` (`L1277-L1298`, `L3020-L3037`, `L3969-L4506`, `L6344-L6480`)**:
  - Defines canonical `review_target_lock(source_root, target_key, *, blocking)` on `source_root / ".devtool" / "state" / "locks" / f"review_{safe_target_key}.lock"` (or `build/reviews/.lock_{safe_target_key}`, with `target_key = f"{epic_dir}:{kind}"`): `run` acquires it non-blocking (`LOCK_EX | LOCK_NB`, failing fast `exit 2` on contention) across archival, execution, and `record_round()`, while sibling decision writers (`run_external_review.py:record_decision_cmd` and `lifecycle_runner.py` `_apply_minor_fixes` [`L3211-L3235`], `_apply_aligned_fixes` [`L3301-L3325`], and `_record_review_decisions` [`L5853-L5918`]) acquire the **same** lock (`blocking=True`, bounded timeout) around their complete read-modify-write updates.
  - Installs `SIGTERM` and `SIGHUP` handlers on the main thread around detached worktree creation, prechecks, and `_run_with_candidate_exhaustion()` with re-entrancy guard `teardown_in_progress`; pre-allocates `attempt_owner_id = f"review-{os.getpid()}-{uuid.uuid4().hex[:12]}"` into `owner["owner_id"]` **before** calling `pool_mod.acquire(owner, ...)` inside an outer `try: ... finally: pool_mod.release(attempt_owner_id, real_home=real_home)` so even a signal interrupting `acquire()` right after lease persistence releases `attempt_owner_id` deterministically and removes `review_worktree`.
  - `_terminate_process_group()` polls both `process.poll() is not None` and `_pgid_is_alive(pgid)` (`os.killpg(pgid, 0)`) for up to `1.0s` after `SIGTERM` and escalates to `os.killpg(pgid, signal.SIGKILL)` whenever either check indicates a surviving process in `pgid`.
- **Two-Root Split (`history_root = source_root` vs `snapshot_root = review_wt.path`), `--auto-quota` `tree_modified` Rotation, `live_log_path` & Invocation-Attributed `startup_idle_timeout` (`LCD-1`)**:
  - Under the held target lock, captures post-archival round-history text (`principal_review.md` / `review_results.md`) from `history_root = source_root` (so `--new-revision` always starts a fresh `Scope: full` Round 1 even when old rounds were committed in `HEAD`), while opening `review_worktree(source_root, target_slug, sha=sha, seed_caches=bool(epic_dir and kind != "principal"))` immediately after `_preflight_has_eligible_candidate()` so `check_epic_readiness.py`, `collect_facts()`, epic artefact/diff reads (`_precompute_delta_inputs` git diffs against `review_wt.path` fed with post-archival `source_root` history!), and candidate `exec_cwd = review_wt.path` all run strictly against the pinned `sha` snapshot. Writes `.raw.log`, `.live.log`, and verdict files under `source_root`, resetting via `reset_detached_worktree(exec_cwd, sha, review_wt.cache_mounts)` and rotating on `tree_modified` when `auto_quota=True` (keeping `exit 2` in single-CLI mode, updating `test_run_external_review.py:416` `assertTrue` -> `assertFalse` via authorized 1-line `(amend)`).
  - `--startup-idle-timeout` (`180.0s` default, `0` disables; bounded by `min(idle_timeout, startup_idle_timeout)` when `idle_timeout > 0`): strict pipe-byte check for eager-streaming `codex`/`kiro`; pipe-byte + `liveness_probe` for buffered `claude`/`agy` wrapping `ps -o pid=,cputime= -g <pgid>` (with `ps -axo pid=,pgid=,cputime=` fallback) inside `try/except` plus **invocation-attributed** session `mtime_ns` checks (`<child_home>/.claude/projects/<encoded_exec_cwd>/` for `claude`, isolated to PID-unique `exec_cwd`; and for `agy`, only post-spawn `brain/<conv_id>/` directories whose transcript/log files contain the literal PID-unique `str(exec_cwd)` token, strictly ignoring unattributable concurrent same-profile conversations).
- **Dirty-File Stderr List, Pool-Lease Read-Only Candidate Preflight & Quota Reset Hints (`L467-L564`, `L2705-L2918`, `L4878-L4883`, `L5068-L5133`)**:
  - Dirty tree prints `"commit or stash your changes before a review:\n  - <entry>"`.
  - Expand `_AUTH_PATTERNS`, `_QUOTA_PATTERNS`, `_MODEL_UNAVAILABLE_PATTERNS`, and structured `AGY_ERROR:` / `Error: Failed to authenticate` / `API Error: 401|403` banner detection in `classify_review_attempt()` (never matching prose essays `> 8` lines lacking structured error banners).
  - `_preflight_has_eligible_candidate()` runs before `review_worktree`, `check_epic_readiness.py`, and `collect_facts()` without acquiring/mutating `agy_profile_leases.json`, `review_runtime.json`, or review files, caching fetched quota dicts for launch reuse and short-circuiting on the first eligible `(provider, profile)` pair (`exit 3` with `_format_quota_reset_hint()` `resets=<time> (<countdown>)` appended strictly to `"quota: ..."` skip details when zero candidates are eligible).

### 4. Principal Auto-Base, Scope-Disclaimer Guard & `--new-revision` (`run_external_review.py`, `lifecycle_runner.py`)

- **`_derive_epic_parent_base(root, epic_dir, fallback_sha)` in `run_principal()` (`L4838-L4938`)**:
  - When `base_sha == sha`, calls `task_contract.git_run(root, "log", "--reverse", "--format=%H", "--", f".devtool/epic/{epic_dir}")` and `task_contract.git_run(root, "rev-parse", "--verify", f"{first_commit}^")` inside `try / except ContractError:` (since `git_run` returns `bytes` and raises `ContractError` on non-zero exit), falling back cleanly to `fallback_sha` on root-commit repositories without a parent.
- **`_SCOPE_DISCLAIMER_RE` in `classify_review_attempt()` (`L2839-L2881`)**:
  - Rejects `verdict == "PASS"` (`0` findings) containing explicit empty-delta scope disclaimers as `unparseable_verdict`.
- **`--new-revision` (`archive_superseded_rounds`) & Fence-Aware `_SYSTEM_LEVEL2_HEADING_RE` Across All 4 Consumers (`LCD-2`)**:
  - Archives active `## Round <M>` blocks into top-of-file `## Superseded Rounds` (immediately below `# ...` H1 and above active `## Round 1`) as `### Revision <K> — Round <M>` with `K = max(existing_revs, default=0) + 1`.
  - `rounds_in()` (`run_external_review.py:2224-L2239`), `critic_review._parse_review_rounds()` (`critic_review.py:548-L560`), and `lifecycle_runner.py` round scanners (`L3219-L3222`, `L3309-L3312`) close active round slices **only** on `_SYSTEM_LEVEL2_HEADING_RE` (`^##\s+Superseded\s+Rounds(?:\b|$)`), never truncating findings below `## Summary` or `## Findings` inside a round; `lifecycle_runner._recorded_review_rounds()` (`L6391-L6406`) and `check_tasks._parse_review_rounds_summary()` (`check_tasks.py:3723-L3762`) strip fenced code blocks before matching `^##\s+Round\s+(\d+)\b` so fenced `## Round 1` text inside archived raw output is ignored.

### 5. Ad-Hoc Artifacts, `--developer-note`, `agy` Plan-Mode Prompts, `FINDING_UNBRACKETED`, `effective_env` `Needs:` & Section `"53"`

- **Ad-hoc & `--doc` persistence (`L3651-L3698`, `L3852-L3890`)**: Write invocation-unique `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>_<utc_ts>_p<pid>.{raw.log,md}` with full Phase A + Phase B triage output without touching `.devtool/epic/` or root `principal_review.md`.
- **`_append_developer_note()` & `agy` plan-mode/`--effort` hygiene (`L1944-L1947`, `L2077-L2151`, `L3152-L3163`, `L4529-L5785`)**: Thread `--developer-note` across all 5 review modes; keep `## Mandatory Dynamic Probing Rule` heading verbatim while adding plan-only static-read guidance for `agy --sandbox --mode plan`; emit `--effort <effort>` on `agy` only when `effort != "none"` and `model_name` lacks an effort suffix (`-(?:light|low|medium|high|xhigh|extra-high)$`).
- **`FINDING_UNBRACKETED`, delta reminder & `collect_facts()` `effective_env` `Needs:` (`LCD-3`, `L839-L848`, `L1085-L1106`, `L1493-L1511`, `L1671-L1859`, `L2380-L2394`, `L4651-L4803`)**:
  - `FINDING_UNBRACKETED` requires leading `Critical|Important|Minor`, `<path>.<ext>:<locator>`, and Unicode `—`/`–`; `delta_round_context()` ends with a 3-line finding/verdict format reminder.
  - `collect_facts()` builds `effective_env` (`os.environ` + `run_task_checks.kit_env`), logs redacted `[Pre-check env] effective:` DB/port keys to `stderr`, validates HLD `spec.needs` and non-`C2`, non-`live` task `Verification` `Needs:` variables parsed via `rows, _ = task_contract.parse_verification(task_text)` against `effective_env` (raising `PreconditionFailedError("Task Verification Needs", f"missing required task Needs env variable(s): {', '.join(missing)}")` when unset), and runs `run_gate(..., env=effective_env)`.
- **Skill Docs & `scripts/verify.sh` Section `"53"`**: Document `Needs:` / `5H` reset wait / `--new-revision` concisely in `principal-review/SKILL.md`, `cross-model-review/SKILL.md`, and `dev-implementation/SKILL.md` (`<= 4500` words) and register all 5 `tests/test_erif_*_integration.py` suites under Section `"53"` of `scripts/verify.sh`.

## Least-Confident Decisions

### LCD-1: Provider-aware `startup_idle_timeout` (`180.0s`) with `ps` and invocation-attributed session `mtime_ns` `liveness_probe` on buffered `claude` and `agy`

- **Assumption**: Polling `ps -o pid=,cputime= -g <pgid>` (wrapped in `try/except` with `ps -axo pid=,pgid=,cputime=` fallback and tolerating non-zero `ps` exit codes) alongside **invocation-attributed** session `mtime_ns` (`<child_home>/.claude/projects/<encoded_exec_cwd>/` for `claude`, and for `agy` only post-spawn `brain/<conv_id>/` directories whose transcript/log files mention PID-unique `str(exec_cwd)`) distinguishes healthy multi-minute buffered `claude -p` / `agy --mode plan` reviews from genuinely wedged processes without letting concurrent same-profile `agy` or unrelated `claude` sessions keep a frozen reviewer alive.
- **If wrong**: If `agy` delays writing `str(exec_cwd)` into `brain/<conv_id>/` during early thinking before tool reads, `pgid` CPU/PID delta tracking still refreshes `last_activity` whenever the spawned `agy` process group consumes CPU or forks helpers (and `--startup-idle-timeout 0` remains an escape hatch). Verified in `task_03` (`tests/test_erif_runner_isolation_and_preflight_integration.py`) against both concurrent unrelated Claude projects and concurrent post-spawn same-profile `agy` `brain/` conversations.
- **Tasks**: `task_03_detached_runner_signals_startup_timeout_and_preflight.md`

### LCD-2: Top-of-file `## Superseded Rounds` (`### Revision <K> — Round <M>`) and fence-aware `_SYSTEM_LEVEL2_HEADING_RE` round parsing across all 4 consumers

- **Assumption**: Placing `## Superseded Rounds` above active `## Round 1` with `### Revision <K> — Round <M>` (`K = max(existing_revs, default=0) + 1`), closing active slices in `rounds_in()`, `critic_review._parse_review_rounds()`, and `lifecycle_runner.py` solely on `^##\s+Superseded\s+Rounds(?:\b|$)`, and stripping fenced code blocks in `lifecycle_runner._recorded_review_rounds()` and `check_tasks._parse_review_rounds_summary()` keeps all 4 consumers aligned on the active revision even when rounds embed `## Findings` headings or archived raw blocks quote `## Round 1`.
- **If wrong**: Another ad-hoc reader splits raw review markdown without ignoring fenced code blocks inside `## Superseded Rounds`. `task_04` tests both embedded `## Findings` subheadings and fenced `## Round 1` inside archived raw output across `run_external_review`, `critic_review`, `lifecycle_runner`, and `check_tasks` (`tests/test_erif_scope_and_revision_integration.py`).
- **Tasks**: `task_04_principal_autobase_disclaimer_guard_and_new_revision.md`

### LCD-3: Strict `<path>.<ext>:<locator>` + Unicode `—`/`–` guard in `FINDING_UNBRACKETED` and `effective_env` task `Needs:` preflight in `collect_facts()`

- **Assumption**: Requiring an explicit dotted file path with colon locator (`[A-Za-z0-9_./-]+\.[A-Za-z0-9_]+:[^\n—–]+?`) followed by `—` or `–` recovers unbracketed `Important task_04.md:Requirement Analysis §1 — defect` findings while never matching conversational bullets (`- Important context: this is good documentation`), and checking non-`C2`, non-`live` task `Verification` `Needs:` variables against `effective_env` (`os.environ` + `kit_env`) catches missing test database/env prerequisites upfront without breaking zero-task HLD fixtures or `kit_env`-injected tokens.
- **If wrong**: Either an existing test fixture defines a task `Needs:` variable satisfied only inside an inline command prefix (`env FOO=1 ...`) or an extensionless path (`bin/d3nexus:42`) appears in an unbracketed finding. `FINDING_UNBRACKETED` additionally allows well-known repo prefix paths (`(?:bin|scripts|skills|tests|rules|hooks)/[A-Za-z0-9_./-]+:[^\n—–]+?`) alongside `<stem>.<ext>:<locator>`, and `task_05` `REGRESSION` runs `tests/test_phase2a_validator_parity.py` and `tests/test_v142_review_contracts_and_title.py` to verify zero regressions.
- **Tasks**: `task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md`

## Impact Analysis

### Semantic Touchpoint Matrix

| Capability | Target Module & Anchor | Owner Task | `Blocked by` | Existing Callers / Suites to Keep Green |
|---|---|---|---|---|
| Detached `review_worktree`, `reset_detached_worktree`, and `HEAD -> INDEX -> WORKTREE` `GATE_LEDGER.md` symmetry (`Obs 2139, 2143, 2166, 2355, 2378`) | `skills/dev-implementation/resources/scripts/proof_workspace.py` (`L90-L132`), `scripts/_bookkeeping_paths.py` (`L15-L85`), `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L1183-L1243`) | `task_01` | None (Wave 1) | `tests/test_vint_proof_workspace_integration.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vlh_review_dirty_check_integration.py` |
| Claude & Codex OAuth `401/403` -> `NEED_LOGIN` & persona OAuth failure patterns (`Obs 2335, 2336`) | `scripts/agy_quota.py` (`fetch_claude_quota` `L3049-L3213`, `fetch_codex_quota` `L3380-L3572`), `scripts/persona_config.py` (`_MODEL_FAILURE_PATTERNS` `L131-L155`) | `task_02` | None (Wave 1) | `tests/test_claude_quota.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_rpe_review_exhaustion.py` |
| Detached runner `exec_cwd`, `SIGTERM`/`SIGHUP` + `PGID` `SIGKILL`, `startup_idle_timeout` (`liveness_probe`), dirty-file stderr list, fast candidate preflight & quota reset hints (`Obs 2167, 2335, 2355, 2367, 2378`) | `skills/dev-implementation/resources/scripts/run_external_review.py` (`L467-L564`, `L1062-L1079`, `L1277-L1490`, `L2705-L2993`, `L3020-L3229`, `L3924-L4506`, `L4878-L4883`, `L5068-L5133`, `L7380-L7548`), `skills/dev-implementation/resources/scripts/test_run_external_review.py` `(amend)` (`L416`) | `task_03` | `task_01`, `task_02` (Wave 2) | `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rpe_lifecycle_and_docs.py` |
| Principal auto-base derivation, `_SCOPE_DISCLAIMER_RE`, `--new-revision` (`K = max + 1`), and fence-aware `_SYSTEM_LEVEL2_HEADING_RE` round slicing (`Obs 2138, 2166, 2306`) | `skills/dev-implementation/resources/scripts/run_external_review.py` (`L2224-L2239`, `L2839-L2881`, `L4806-L4938`, `L7380-L7548`), `skills/dev-implementation/resources/scripts/critic_review.py` (`L536-L565`), `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L3211-L3235`, `L3301-L3325`, `L5853-L5918`, `L6391-L6407`), `skills/check-tasks/resources/scripts/check_tasks.py` (`L3720-L3762`) | `task_04` | `task_03` (Wave 3) | `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`, `tests/test_check_tasks_kanban_and_telemetry_fixes.py` |
| Ad-hoc/`--doc` `build/reviews/` artifacts, 5-path `--developer-note`, `agy` plan-mode/`--effort`, `FINDING_UNBRACKETED`, `collect_facts()` `effective_env` `Needs:`, review docs & Section `"53"` (`Obs 0050, 2167, 2259, 2264, 2273, 2342`) | `skills/dev-implementation/resources/scripts/run_external_review.py` (`L839-L848`, `L1085-L1106`, `L1493-L1511`, `L1671-L1859`, `L1944-L1947`, `L2077-L2151`, `L2380-L2394`, `L3152-L3163`, `L3651-L3698`, `L3852-L3890`, `L4509-L5785`), `skills/dev-implementation/references/external-review-prompt.md` (`L56-L62`), `skills/principal-review/references/principal-review-prompt.md` (`L43-L49`), `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-implementation/SKILL.md`, `scripts/verify.sh` (`L719-L725`) | `task_05` | `task_01`, `task_02`, `task_03`, `task_04` (Wave 4) | `tests/test_phase2a_validator_parity.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `bash scripts/verify.sh --static-only --quiet` |

Charter & pinned-literal check (`Check 1`): `scripts/verify.sh` (`task_05`) matches `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` (`task_05`) matches `behaviour_doc_paths`; all five tasks carry `review_tier: "full"`. Only one pre-existing test line in the entire repository is amended (`skills/dev-implementation/resources/scripts/test_run_external_review.py:416` `assertTrue` -> `assertFalse`, owned exclusively by `task_03`), and all Sub-Epic C1b modules (`persona_config.build_dispatch_argv()`, `agy_dispatch.py`, `manage_worker_pool.py`, `full_auto_mode.py`) remain untouched.

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory or symlink, and all CLI additions (`--new-revision`, `--startup-idle-timeout`) and helper predicates (`review_worktree`, `reset_detached_worktree`, `is_append_only_gate_ledger_change`) are backward-compatible internal extensions.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/external-review-isolation-and-failover.xml tests/test_erif_worktree_and_bookkeeping_integration.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_e2e_acceptance_integration.py -> build/test-results/external-review-isolation-and-failover.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Detached `<slug>-review-<pid>` lifecycle & `HEAD -> INDEX -> WORKTREE` `GATE_LEDGER.md` symmetry | `proof_workspace.py`, `scripts/_bookkeeping_paths.py` | `run_external_review.py`, `verify_polyglot_registry.py` | Tier C1 temp git repos, linked worktrees, & partial-staging `git add` index fixtures |
| HTTP `401/403` -> `NEED_LOGIN` quota preflight vs `URLError` offline fallback | `scripts/agy_quota.py`, `scripts/persona_config.py` | `run_external_review.py:evaluate_provider_quota`, `dev_config.py` | Tier C1 mocked `HTTPError(401/403/503)` & `URLError` fixtures with `.claude.json` cache |
| Signal/`PGID` `SIGKILL` teardown, provider-aware `startup_idle_timeout`, & pre-pytest fast candidate preflight | `run_external_review.py` | Stage 2 `/principal-review`, Stage 3 `/cross-model-review`, `agy_profile_pool.py` | Tier C1 live subprocess `SIGTERM`/`SIGHUP` + `SIG_IGN` grandchild reaper + mock CLI binaries |
| Principal auto-base, `_SCOPE_DISCLAIMER_RE`, & `--new-revision` (`K = max + 1`) round archival | `run_external_review.py`, `lifecycle_runner.py` | `critic_review.py`, `lifecycle_runner.py`, `check_tasks.py` | Tier C1 multi-commit git history & multi-revision round parsing across all 4 consumers |
| Ad-hoc/`--doc` `build/reviews/` artifacts, `--developer-note`, `agy` plan prompts, `FINDING_UNBRACKETED`, `effective_env` `Needs:` & Section `"53"` | `run_external_review.py`, prompt templates, `SKILL.md` docs, `scripts/verify.sh` | Standalone `--doc`/ad-hoc CLI users, Gate 4 pre-checks, `scripts/verify.sh` | Tier C1 end-to-end CLI runs across all 5 review modes + `verify.sh --static-only` |

## Verification Environment

- **Data Isolation**: Every test creates temporary git repositories, detached review worktrees, fake provider CLI executables (`claude`, `codex`, `kiro-cli`, `agy`), and isolated `agy_profile_leases.json` / `HOME` directories strictly inside pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`.
- **Zero External Network or Live LLM Calls**: All five tasks exercise local Python 3 stdlib code, mocked `urllib.request.urlopen` handlers, and local Python/POSIX stub scripts on `PATH` with zero outbound network requests or live model invocations.
- **Forbidden Live Stores**: This checkout's live `.devtool/state/`, `.devtool/GATE_LEDGER.md`, `.worktrees/`, `.vscode/settings.json`, `<REAL_HOME>/.d3nexus/agy_profile_leases.json`, `~/antigravity_homes/`, `~/.claude`, and `~/.codex`. Read-only assertions on tracked kit files (`skills/**/*.md`, `scripts/verify.sh`) are permitted. No task requires any external `Needs` environment variable.
- **Live-store sentinel**: `task_01` (`tests/test_erif_worktree_and_bookkeeping_integration.py::test_erif_hp_01_review_worktree_lifecycle_reset_and_live_store_sentinel`) snapshots the checkout's `.devtool/state/` and simulated `REAL_HOME` lease directory before and after `review_worktree()` / `reset_detached_worktree()` execution to prove zero writes escape `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 25 scenarios (`ERIF-HP-01`..`ERIF-HP-07`, `ERIF-EC-01`..`ERIF-EC-06`, `ERIF-ST-01`..`ERIF-ST-04`, `ERIF-AR-01`..`ERIF-AR-04`, `ERIF-FR-01`..`ERIF-FR-04`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Four-Wave Conflict-Free Execution DAG (`0` Concurrent `Allowed files` Overlaps)**:
  - **Wave 1 (Parallel across 2 file-disjoint tasks)**: `task_01` (`proof_workspace.py`, `_bookkeeping_paths.py`, `verify_polyglot_registry.py`) and `task_02` (`agy_quota.py`, `persona_config.py`).
  - **Wave 2**: `task_03` (`run_external_review.py` detached execution, signals/`PGID`, `startup_idle_timeout`, dirty-file stderr list, fast candidate preflight, `AGY_ERROR`/OAuth failover, and `test_run_external_review.py:416` `(amend)` — blocked by `task_01`, `task_02`).
  - **Wave 3**: `task_04` (`run_external_review.py` principal auto-base, `_SCOPE_DISCLAIMER_RE`, `--new-revision`, `rounds_in()`, and `lifecycle_runner.py` round scanners — blocked by `task_03`).
  - **Wave 4 (Final Level-2 Tier C & Load-Bearing Wiring)**: `task_05` (`run_external_review.py` ad-hoc/`--doc` persistence, 5-path `--developer-note`, `agy` plan-mode/`--effort`, `FINDING_UNBRACKETED`, `collect_facts()` `effective_env` `Needs:`, prompt templates, `SKILL.md` docs, and `scripts/verify.sh` Section `"53"` — blocked by `task_01`..`task_04`).
- **Rollback Plan**: All changes are stdlib-only and backward-compatible with existing `.devtool/epic/*/{principal_review,review_results}.md` files; reverting the epic merge commit cleanly restores prior single-checkout review execution without data migration.
- **Post-Merge Observation Archival (Stage 4 / Gate 5)**: Upon Stage 4 local merge into `main`, close and archive Observations `0050, 2138, 2139, 2143, 2166, 2167, 2259, 2264, 2273, 2306, 2335, 2336, 2342, 2355, 2367, 2378` via `./bin/d3nexus obs-close` before opening Sub-Epic C1b.

## Kanban Tasks Breakdown

1. [Task 01](task_01_detached_review_workspace_and_ledger_bookkeeping.md) — Add `review_worktree()` (`<primary>/.worktrees/<safe_name>-review-<pid>`) and `reset_detached_worktree()` in `proof_workspace.py`, plus `is_append_only_gate_ledger_change()` (`HEAD -> INDEX -> WORKTREE`) in `scripts/_bookkeeping_paths.py` wired into `verify_polyglot_registry.py` (`Obs 2139, 2143, 2166, 2355, 2378`) (`ERIF-HP-01`, `ERIF-HP-02`, `ERIF-EC-01`, `ERIF-FR-01`; `review_tier: "full"`).
2. [Task 02](task_02_oauth_401_quota_failover_and_failure_patterns.md) — Catch `urllib.error.HTTPError` `401/403` ahead of offline fallback in `fetch_claude_quota()` and `fetch_codex_quota()` (`scripts/agy_quota.py`) to return `status="NEED_LOGIN"` (`isLive=False`), and extend `scripts/persona_config.py:_MODEL_FAILURE_PATTERNS` for OAuth refresh failures (`Obs 2335, 2336`) (`ERIF-HP-03`, `ERIF-EC-02`, `ERIF-AR-01`, `ERIF-FR-02`; `review_tier: "full"`).
3. [Task 03](task_03_detached_runner_signals_startup_timeout_and_preflight.md) — Wire `review_worktree`, `_review_signal_teardown_guard` (`SIGTERM`/`SIGHUP`), `PGID` `SIGKILL` `_terminate_process_group`, `live_log_path`, provider-aware `startup_idle_timeout` (`liveness_probe` with `try/except`-guarded `ps`), `--auto-quota` `tree_modified` reset/rotation, dirty-path stderr list, `AGY_ERROR`/OAuth patterns, `_preflight_has_eligible_candidate()`, and `_format_quota_reset_hint()` in `run_external_review.py` + 1-line `test_run_external_review.py:416` `(amend)` (`Obs 2167, 2335, 2355, 2367, 2378`) (`ERIF-HP-04`, `ERIF-EC-03`, `ERIF-ST-01`, `ERIF-ST-02`, `ERIF-AR-02`, `ERIF-FR-03`; `LCD-1`; `review_tier: "full"`).
4. [Task 04](task_04_principal_autobase_disclaimer_guard_and_new_revision.md) — Implement `ContractError`-safe `_derive_epic_parent_base()` in `run_principal()`, `_SCOPE_DISCLAIMER_RE` in `classify_review_attempt()`, `--new-revision` (`archive_superseded_rounds` with `K = max(existing_revs, default=0) + 1` and top-of-file `## Superseded Rounds`), and fence-aware `_SYSTEM_LEVEL2_HEADING_RE` slice parsing across `run_external_review.py`, `critic_review.py`, `lifecycle_runner.py`, and `check_tasks.py` (`Obs 2138, 2166, 2306`) (`ERIF-HP-05`, `ERIF-EC-04`, `ERIF-EC-05`, `ERIF-ST-03`, `ERIF-AR-03`; `LCD-2`; `review_tier: "full"`).
5. [Task 05](task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md) — Persist `--doc`/ad-hoc `.raw.log` and `.md` under `build/reviews/`, plumb `--developer-note` across all 5 entry points, adapt `agy --mode plan` prompts and `--effort`, add `FINDING_UNBRACKETED` + `delta_round_context()` reminder, enforce `effective_env` (`os.environ` + `kit_env`) + redacted DB/port disclosure + non-`C2` task `Needs:` preflight in `collect_facts()`, update `SKILL.md` docs, and register Section `"53"` in `scripts/verify.sh` (`Obs 0050, 2167, 2259, 2264, 2273, 2342`) (`ERIF-HP-06`, `ERIF-HP-07`, `ERIF-EC-06`, `ERIF-ST-04`, `ERIF-AR-04`, `ERIF-FR-04`; `LCD-3`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Verification Strategy**: Five one-per-task `tests/test_erif_*_integration.py` integration suites (non-AC-changing). The Stage 1 spec's Verification Strategy grouped runner detached-worktree/signal/startup tests with `proof_workspace.py`/`_bookkeeping_paths.py` under item 1 and paired `test_erif_prompts_parser_and_env_integration.py` + `test_erif_e2e_acceptance_integration.py` under item 4. To keep Wave 1 (`task_01`, `task_02`) and Wave 2 (`task_03`) 100% file-disjoint with one dedicated integration suite per task registered under Section `"53"` of `scripts/verify.sh`, the five suites are named `tests/test_erif_worktree_and_bookkeeping_integration.py` (`task_01`), `tests/test_erif_oauth_and_quota_preflight_integration.py` (`task_02`), `tests/test_erif_runner_isolation_and_preflight_integration.py` (`task_03`), `tests/test_erif_scope_and_revision_integration.py` (`task_04`), and `tests/test_erif_e2e_acceptance_integration.py` (`task_05`), covering 100% of the spec's verification assertions.
- **[SE-02] Component Design §1.3 (`liveness_probe` `ps` portability & race safety)**: Portable `ps` process-group query wrapped in `try/except` (non-AC-changing). Per Role 1.0's Stage 2 technical note and macOS/POSIX process-group semantics, `liveness_probe` wraps `ps` execution (`ps -o pid=,cputime= -g <pgid>` with fallback/filter over `ps -axo pid=,pgid=,cputime=`) inside `try/except (OSError, subprocess.SubprocessError, ValueError)` and treats non-zero `ps` exit codes cleanly as no active sample when `pgid` exits mid-poll.
- **[SE-03] Task 02 & Task 03 `V4 TIER-B` Legacy File Flags & Task 05 Manifest Sync**: Scoped core lint/type flags on legacy `scripts/agy_quota.py` and `test_run_external_review.py` (Role 1.0 Option 1 approved, non-AC-changing). `scripts/agy_quota.py` (`6633` lines, outside `.agents/quality/python-quality.json`) carries pre-existing `ruff` (`S110`/`FURB162`) and untyped legacy `mypy` warnings on untouched lines `396-5672`; `task_02` and `task_03` run full strict `ruff check` and `mypy` on `scripts/persona_config.py`, `run_external_review.py`, and new `tests/test_erif_*.py` suites while running syntax/undefined-name `ruff check --select E9,F63,F7,F82` and core `mypy` checks on `scripts/agy_quota.py` and legacy `unittest` `test_run_external_review.py`, and `task_05` syncs the 4 additional manifest paths added to `.agents/quality/python-quality.json` on `main` (`95c279f1`).
- **[SE-04] Pinned Existing-Test Audit (`tests/test_gfhs_vscode_settings_guard.py:442-450`)**: Authorized 2-line detached-worktree isolation amendment in `test_gfhs_st_01_rejects_key_type_precision_and_overflow_mutations` (Role 2.1 Rule 9 late `(amend)`, non-AC-changing). Identical to `test_run_external_review.py:416`, `test_gfhs_st_01` writes relative `.vscode/settings.json` inside `codex`'s `cwd`; under `ERIF-ST-01` detached `review_worktree`, `run_external_review.py` still rejects the mutated review worktree with exit `2` while leaving `repo/.vscode/settings.json` untouched at `original_bytes`, and direct `tree_changes()` verification confirms `restore_benign_vscode_window_title()` never overwrites `mutated_bytes`.

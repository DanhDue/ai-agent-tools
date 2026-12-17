# External Review Detached Worktree Isolation, OAuth Failover, and Parser Hardening

- **Status**: Approved (Gate 1 passed at `9f38a135`)
- **Date**: 2026-12-17
- **PIC**: trananh
- **Change kind**: feature
- **Target Epic**: `external_review_isolation_and_failover`
- **Design model**: `gemini-4-carbon-high` (Role 2.1 AI Architect & Reviewer)
- **Tracked Observations**: `#0050`, `#2138`, `#2139`, `#2143`, `#2166`, `#2167`, `#2259`, `#2264`, `#2273`, `#2306`, `#2335`, `#2336`, `#2342`, `#2355`, `#2367`, `#2378`

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Problem Statement and Goals](#problem-statement-and-goals)
- [Structural Inventory](#structural-inventory)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Component Design](#component-design)
- [Concurrency, Locking, and Pinned Existing-Test Audit](#concurrency-locking-and-pinned-existing-test-audit)
- [Verification Strategy](#verification-strategy)
- [Risks and Dependencies](#risks-and-dependencies)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| Shared-checkout execution loses 15–22 min review rounds on concurrent commits and aborts `--auto-quota` when `agy` writes `:memory:/` (`#2139`, `#2143`, `#2166`, `#2378`) | `skills/dev-implementation/resources/scripts/run_external_review.py:1464,3093` spawns all external CLI reviewers directly in `cwd=root`. `tree_changes()` (`L5903-5917`) treats `head_of(root) != sha` or any untracked path created in `root` as `tree_modified`, and `_run_with_candidate_exhaustion()` (`L3924-3966,4074-4100,4301-4329`) unconditionally exits `2` on `tree_modified` without rotating. Meanwhile `skills/dev-implementation/resources/scripts/proof_workspace.py:110-132` already provides `proof_worktree()` with `AMBIENT_GIT` stripping, `check_disk_budget`, `link_shared_caches`, and `finally:` `git worktree remove --force`. | Generalize `proof_workspace.py` with a PID-salted `review_worktree(source_wt, name)` helper (`<primary>/.worktrees/<name>-review-<pid>`), execute external CLI review candidates inside the detached worktree, copy verdicts/logs back to `source_wt`, and reset-plus-rotate on `tree_modified` when `--auto-quota` is active while preserving fail-closed `exit 2` in single-CLI mode. |
| Dead `agy` pool profiles stall `900s` per profile with no live log on disk, and `SIGTERM`/`SIGHUP` or timeout can orphan child `PGID` members, worktrees, or leases (`#2378`) | `run_external_review.py:4019-4033,4215-4229,4372-4386` passes `live_log_path=None` to `_execute_candidate()`, `_execute_streaming()` (`L1327-1443`) applies the full `idle_timeout` (`900.0s` default) uniformly, `claude -p` (`L2092`, default `--output-format text`) and `agy --mode plan` (`L2135`) buffer stdout for minutes during healthy deep-thinking/tool-read runs whereas `codex exec` and `kiro-cli chat` stream startup bytes immediately, `_install_sigterm_forwarder()` (`L3020-3037,3087`) wraps only `_spawn_managed_process()` (`SIGTERM` only, no `SIGHUP`, no `SIGKILL`), and `_terminate_process_group()` (`L1277-1298`) returns early once `process.poll() is not None` without reaping surviving grandchildren in `pgid`. | Stream to a concrete `build/reviews/*.live.log`; apply provider-aware `startup_idle_timeout` (`180.0s` strict pipe-byte check on streaming `codex`/`kiro`, and pipe-byte + secondary `pgid`/transcript `mtime` liveness check on buffered `claude`/`agy`); install an outer `SIGTERM`+`SIGHUP` teardown guard around `review_worktree` + pool leases; and escalate `_terminate_process_group()` to `os.killpg(pgid, signal.SIGKILL)` whenever `os.killpg(pgid, 0)` shows any surviving member in `pgid`. |
| Uncommitted `.devtool/GATE_LEDGER.md` blocks `/principal-review` after `--gate 1`/`--gate 2`, and dirty-tree errors omit file names (`#2355`) | `scripts/_bookkeeping_paths.py:15-48` exempts `.devtool/state` and `quota_dashboard.html` only; `run_external_review.py:1062-1079,5068-5070` blocks on `.devtool/GATE_LEDGER.md` and prints `"commit or stash your changes before a review"` without listing paths; `skills/quality_check/resources/scripts/verify_polyglot_registry.py:1183-1243` likewise rejects uncommitted `.devtool/GATE_LEDGER.md`, whereas `prove_epic_tests.py:57,353-368` exempts `.devtool/`. | Add `is_append_only_gate_ledger_change(root)` in `scripts/_bookkeeping_paths.py` verifying monotonic append-only Markdown table rows across `HEAD -> INDEX -> WORKTREE` (`HEAD:.devtool/GATE_LEDGER.md` and `:.devtool/GATE_LEDGER.md` vs working tree), apply it symmetrically in `run_external_review.py:blocking_changes()` and `verify_polyglot_registry.py:_check_clean_working_tree()`, and list every blocking path in the `exit 2` error message. |
| Claude OAuth `401/403` falls back to cached `ACTIVE` quota and aborts `--auto-quota` with `exit 2` (`#2335`, `#2336`) | `scripts/agy_quota.py:3073-3139` catches `except Exception:` in `fetch_claude_quota()` and falls back to `.claude.json` `cachedUsageUtilization` (`status="ACTIVE"` when `get_claude_oauth_token` at `L2340-2465` returns `is_logged_in=True`); `fetch_codex_quota()` (`L3380-3525`) has the same `except Exception:` cache fallback. At runtime, `run_external_review.py:2738-2753` (`_AUTH_PATTERNS`) misses `"Failed to authenticate: OAuth session expired and could not be refreshed"`, falling through to `bad_review` (`exit 2` at `L2912-2917`). | Catch `urllib.error.HTTPError` with `code in (401, 403)` explicitly in `fetch_claude_quota()` (and `fetch_codex_quota()`) to return `status="NEED_LOGIN"` (`isLive=False`) while keeping offline `URLError`/timeout cache fallback intact; expand `_AUTH_PATTERNS` and `AGY_ERROR` stream classification in `run_external_review.py`. |
| Candidate exhaustion (`exit 3`) runs *after* expensive pre-checks and omits quota reset times (`#2367`) | `run_external_review.py:4878-4883,5128-5133` runs `check_epic_readiness.py` / `collect_facts()` before `_run_with_candidate_exhaustion()`, and `evaluate_provider_quota()` (`L467-564`) ignores `resetTimeLocal` / `countdown` fields already populated by `scripts/agy_quota.py:3164-3195,3436-3466,3864-3888,4730-4932`. | Run a fast pre-launch candidate-eligibility preflight (`< 1s`) before `check_epic_readiness.py` and `collect_facts()` so zero-candidate runs fail fast with `exit 3`, and include `resets=<resetTimeLocal> (<countdown>)` in quota-skip ledger lines without adding `"quota"` to auth/binary skips (`lifecycle_runner.py:6444-6475`). |
| `--kind principal` with `base == HEAD` accepts scope-disclaiming empty-diff `PASS` verdicts, and revised epics have no `--new-revision` epoch reset (`#2138`, `#2166`, `#2306`) | `run_external_review.py:4838-4858` only warns when `base_sha == sha`; `classify_review_attempt()` (`L2839-2881`) accepts `"This verdict covers that empty delta only; it does not sign off the architecture.\nVerdict: PASS"` as `AUTO_PASS_CLEAN`. Under `MAX_REVIEW_ROUNDS = 2` (`L114`), `rounds_in()` (`L2224-2239`) has no revision archive mechanism, and `check_tasks.py:3723-3762` sweeps lines *after* the last `## Round N` into `parts[-1]`. | Auto-derive `effective_base_sha` in `run_principal()` from the parent of the earliest commit touching `.devtool/epic/<epic_dir>/` when `base_sha == sha`; reject scope-disclaiming empty-diff `PASS` prose as `unparseable_verdict`; add `--new-revision` archiving prior rounds into a top-of-file `## Superseded Rounds` section with `### Revision <K> — Round <N>` (`K = max(existing_revs, default=0) + 1`) and close `rounds_in()` slices only on reserved system headings (`^##\s+Superseded\s+Rounds\b`) rather than arbitrary `## ` headings. |
| Standalone `--doc` and ad-hoc code reviews discard raw logs and triage files, `--developer-note` is dropped outside `run_principal`, and `agy --mode plan` receives shell instructions (`#2259`, `#2273`) | `_finish_verdict()` -> `_stream_adhoc_verdict()` (`run_external_review.py:3651-3698,3866-3877`) prints to `stdout` without receiving `out` or `cls` Red-Team metadata and writes zero files under `build/reviews/`. `args.developer_note` is read only in `run_principal()` (`L4901,4925-4926`) and dropped in `run_principal_doc()` (`L4529-4538`), `run_adhoc_code()` (`L4950-4962`), `run()` (`L5177-5198`), and `run_local()` (`L5688-5785`). `skills/dev-implementation/references/external-review-prompt.md:56-62`, `skills/principal-review/references/principal-review-prompt.md:43-49`, and `_render_diff_payload()` (`L1944-1947`) instruct shell execution even for `agy --sandbox --mode plan`. | Persist both `.raw.log` and full Phase A + Phase B triage `.md` under `build/reviews/` for ad-hoc and `--doc` verdicts; thread `--developer-note` across all 5 review entry points; add plan-mode read-only static probe guidance under the preserved `## Mandatory Dynamic Probing Rule` heading and in `_render_diff_payload()`, and pass `--effort` to `agy` only when `effort != "none"` and `model_name` lacks an effort suffix. |
| `parse_findings()` misses unbracketed `Severity path:loc — problem` lines, and `collect_facts()` skips task-table `Needs:` validation & `kit_env` parity (`#0050`, `#2167`, `#2264`, `#2342`) | `FINDING` (`run_external_review.py:839-843`) requires literal `[Severity]` brackets; `test_run_external_review.py:695-703` pins that `- Important context: this is good documentation` returns `[]`. `collect_facts()` (`L1688-1706`) checks only explicit HLD `spec.needs`, uses raw `os.environ` (`_build_child_env` at `L1085-1106`), and prints no inherited DB/port notice. | Add a strict fallback regex `FINDING_UNBRACKETED` requiring an explicit `<artefact>:<locator>` token followed by `—` or `–` (never matching generic `Important <word>: <prose>`), reiterate finding format at the end of `delta_round_context()`, construct `effective_env` (`os.environ` + `_worktree_storage` / `kit_env`) + DB/port disclosure in `collect_facts()`, and validate non-live, non-`C2` task `Verification` `Needs:` variables against `effective_env` when HLD `Integration results:` commands are present. |

## Shared Contract Warnings

No `shared-contracts/` directory or symlink exists in `ai-agent-tools` (verified on `main` at `6fb3ae64`). All CLI flags (`--new-revision`, `--startup-idle-timeout`) and helper functions (`review_worktree`, `is_append_only_gate_ledger_change`) are backward-compatible internal kit extensions. Zero shared-contract drift warnings apply.

## Problem Statement and Goals

External cross-model review (`run_external_review.py`) is the load-bearing Stage 2 (`/principal-review`) and Stage 3 (`/cross-model-review`) quality gate under `ADR 0002`, yet sixteen active field observations (`C-B3-04`) expose five operational failure modes in daily multi-agent runs:

1. **Shared-checkout fragility and 30-minute `agy` stalls (`#2139`, `#2143`, `#2166`, `#2355`, `#2378`)**: Running reviewers directly inside the caller's checkout discards completed 20-minute rounds whenever `HEAD` advances on a shared branch, blocks `/principal-review` on freshly stamped `.devtool/GATE_LEDGER.md` rows without naming dirty files, aborts `--auto-quota` rotation when `agy` creates `:memory:/` in `cwd`, and burns `900s` per unresponsive profile before any output byte arrives.
2. **Masked OAuth expiry and late quota exhaustion (`#2335`, `#2336`, `#2367`, `#2167`)**: `fetch_claude_quota()` masks HTTP `401`/`403` behind cached `ACTIVE` utilization, `_AUTH_PATTERNS` misses modern Claude OAuth refresh errors and `AGY_ERROR` banners, and `run_external_review.py` runs multi-minute HLD test suites *before* discovering that every candidate is out of quota (without printing reset times).
3. **False `AUTO_PASS_CLEAN` on empty diffs and rigid 2-round walls after redesigns (`#2138`, `#2166`, `#2306`)**: Committing epic docs on the base branch yields `base_sha == sha` and allows scope-disclaiming `"Verdict: PASS"` replies to pass Gate 2 unreviewed, while substantively revised epics have no `--new-revision` mechanism to archive superseded rounds cleanly under `MAX_REVIEW_ROUNDS = 2`.
4. **Ephemeral ad-hoc data loss, dropped `--developer-note`, and `agy` plan-mode tool denials (`#2259`, `#2273`)**: Standalone `--doc` and ad-hoc code reviews write zero files to `build/reviews/`, `--developer-note` is silently ignored outside epic `principal` mode, and `agy --sandbox --mode plan` is instructed to run shell commands (`python3 -c`, `git diff`) that its sandbox rejects.
5. **Unbracketed inline finding drops and unvalidated pre-check environments (`#0050`, `#2167`, `#2264`, `#2342`)**: Reviewers emitting `Important file.py:42 — defect` without `[Important]` brackets trigger `unparseable_verdict` or silent drops, and `collect_facts()` runs HLD integration suites in the caller's raw environment without checking task-table `Needs:` variables or disclosing inherited DB/port variables.

### Goals

- Isolate every external CLI review attempt inside an ephemeral detached worktree at `candidate_sha`, copy back only validated verdicts and raw/live logs, rotate cleanly on sandbox dirtiness under `--auto-quota`, and cap pre-first-byte startup stalls at `<= 180s`.
- Exempt append-only `.devtool/GATE_LEDGER.md` additions symmetrically in `run_external_review.py` and `verify_polyglot_registry.py`, and list exact blocking paths whenever a dirty tree refuses a review.
- Fail over cleanly on HTTP `401`/`403` OAuth expiry and `AGY_ERROR` banners, check candidate quota availability *before* expensive pre-checks, and print quota reset times and countdowns on `exit 3`.
- Auto-derive `effective_base_sha` for `--kind principal` when `base_sha == sha`, reject scope-disclaiming empty-diff `PASS` verdicts, and support `--new-revision` round archival compatible with every downstream round parser.
- Persist raw logs and full Markdown triage reports under `build/reviews/` for ad-hoc and `--doc` verdicts, thread `--developer-note` across all review modes, adapt probing instructions for `agy --mode plan`, parse unbracketed `Severity path:loc — problem` findings safely, and enforce task `Needs:` + `kit_env` parity in `collect_facts()`.

## Structural Inventory

- **No new daemons, background services, or databases.**
- **Extended workspace module (`skills/dev-implementation/resources/scripts/proof_workspace.py`)**:
  - New context manager `review_worktree(source_wt: Path, name: str, *, seed_caches: bool = False) -> Iterator[ProofWorkspace]` creating `<primary>/.worktrees/<safe_name>-review-<pid>` detached at `HEAD` and `reset_detached_worktree(wt_path: Path, cache_mounts: tuple[str, ...] = ()) -> None`.
- **Extended bookkeeping helper (`scripts/_bookkeeping_paths.py`)**:
  - New predicate `is_append_only_gate_ledger_change(root: Path) -> bool` consumed symmetrically by `run_external_review.py:blocking_changes()` and `verify_polyglot_registry.py:_check_clean_working_tree()`.
- **Extended CLI flags on `run_external_review.py run`**:
  - `--new-revision`: archives existing completed/incomplete rounds in `principal_review.md` or `review_results.md` under a top-of-file `## Superseded Rounds` section (`### Revision <K> — Round <N>`) before starting fresh at `## Round 1`.
  - `--startup-idle-timeout <seconds>` (default `180.0`, `0` disables; bounded by `min(startup_idle_timeout, idle_timeout)` when `idle_timeout > 0`): pre-first-byte stall timeout for external CLI candidates.
- **Updated quota & prompt surfaces**:
  - `scripts/agy_quota.py` (`fetch_claude_quota`, `fetch_codex_quota` HTTP `401`/`403` -> `NEED_LOGIN`), `skills/dev-implementation/references/external-review-prompt.md`, `skills/principal-review/references/principal-review-prompt.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, and `skills/dev-implementation/SKILL.md`.
- **Verification registration (`scripts/verify.sh`)**:
  - Section `"53"` registering the dedicated `tests/test_erif_*_integration.py` suites.

## Architecture and Data Flow

```mermaid
flowchart TD
    CLI["run_external_review.py run"] --> FLAGS["Validate CLI flags & --new-revision"]
    FLAGS --> DIRTY{"blocking_changes(source_wt)<br/>(HEAD -> INDEX -> WORKTREE GATE_LEDGER.md)"}
    DIRTY -->|"non-empty"| EXIT2A["Exit 2: print dirty file list"]
    DIRTY -->|"clean"| PREFLIGHT{"Fast Candidate Preflight (<1s)<br/>PATH + cross-family + OAuth 401/403 + quota"}
    PREFLIGHT -->|"0 eligible pairs"| EXIT3A["Exit 3: print SKIPPED ledger<br/>with resetTimeLocal & countdown"]
    PREFLIGHT -->|">=1 eligible pair"| BASE["Resolve effective_base_sha<br/>(auto-derive epic parent if principal base==HEAD)"]
    BASE --> FACTS["Pre-checks on source_wt:<br/>check_epic_readiness or collect_facts<br/>(effective_env = os.environ + kit_env + Needs check)"]
    FACTS --> RWT["Enter SIGTERM/SIGHUP guard + review_worktree<br/>.worktrees/<slug>-review-<pid> at candidate_sha"]
    RWT --> SPAWN["Spawn candidate (start_new_session, live_log_path)<br/>provider-aware startup_idle -> active idle_timeout"]
    SPAWN --> CLASSIFY{"classify_review_attempt()<br/>(tree_changes on review_wt, AGY_ERROR,<br/>scope-disclaimer guard, FINDING_UNBRACKETED)"}
    CLASSIFY -->|"tree_modified / timeout / auth / quota<br/>under --auto-quota (killpg SIGKILL)"| RESET["reset_detached_worktree() & rotate candidate"]
    RESET --> SPAWN
    CLASSIFY -->|"valid verdict"| PERSIST["Write verdict to source_wt:<br/>principal_review.md / review_results.md<br/>or build/reviews/<slug>_<kind>_adhoc_<sha7>.{md,raw.log}"]
    PERSIST --> CLEANUP["finally (or SIGTERM/SIGHUP SystemExit):<br/>release agy lease + git worktree remove --force & prune"]
```

## Component Design

### 1. Bookkeeping Symmetry (`#2355`) and Detached Review Worktree + Startup Supervision (`#2139`, `#2143`, `#2166`, `#2378`)

1. **Append-Only `.devtool/GATE_LEDGER.md` Exemption Across `HEAD -> INDEX -> WORKTREE` & Dirty-File Disclosure (`#2355`)**:
   - In `scripts/_bookkeeping_paths.py`, add `GATE_LEDGER_REL_PATH = ".devtool/GATE_LEDGER.md"` and `is_append_only_gate_ledger_change(root: Path) -> bool`:
     - Strips ambient `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` on all git subprocesses and immediately returns `False` if unmerged conflict stages exist (`git -C <root> ls-files -u -- .devtool/GATE_LEDGER.md` is non-empty).
     - Reads all three versions: committed `head_bytes` (`git -C <root> show HEAD:.devtool/GATE_LEDGER.md`), staging-index `index_bytes` (`git -C <root> show :.devtool/GATE_LEDGER.md`), and working-tree `worktree_bytes` (`<root>/.devtool/GATE_LEDGER.md`).
     - Validates monotonic append-only progression across **both** transitions **`HEAD -> INDEX`** and **`INDEX -> WORKTREE`** via helper `_is_valid_ledger_append(base_text: str, next_text: str) -> tuple[bool, bool]` (returning `(is_valid_or_equal, has_appended_rows)`):
       1. Normalizes at most one missing trailing `\n` at EOF of `base_text`; if `next_text == base_text`, returns `(True, False)`.
       2. Requires `next_text.startswith(normalized_base)` (so any deletion, line edit, or reordering staged in `INDEX` — even if hidden by later appends in `WORKTREE` — immediately returns `(False, False)`!).
       3. Requires every non-empty line in `next_text[len(normalized_base):]` to match a valid Markdown ledger table row `r"^\|[^|\n]+(?:\|[^|\n]*)+\|\s*$"` (rejecting arbitrary prose edits, partial lines, or binary bytes).
     - `is_append_only_gate_ledger_change(root)` returns `True` iff both `_is_valid_ledger_append(head_text, index_text)` and `_is_valid_ledger_append(index_text, worktree_text)` succeed and at least one transition appended rows.
   - Wire `is_append_only_gate_ledger_change(root)` into both `run_external_review.py:blocking_changes()` (`L1062-1079`) and `skills/quality_check/resources/scripts/verify_polyglot_registry.py:_check_clean_working_tree()` (`L1183-1243`) alongside `is_title_only_settings_change(root)`, preserving Producer–Validator Invariant Symmetry (`test_bookkeeping_paths.py:111-126`).
   - Update `run_external_review.py:5068-5070` so when `dirty = blocking_changes(root, getattr(args, "epic_dir", None))` is non-empty, stderr prints:
     ```text
     commit or stash your changes before a review:
       - <status_entry_1>
       - <status_entry_2>
     ```
     preserving the pinned substring `"commit or stash your changes before a review"`.

2. **Detached `review_worktree` Lifecycle, `SIGTERM`/`SIGHUP` Teardown Guard & `--auto-quota` Sandbox Rotation (`#2139`, `#2143`, `#2166`, `#2378`)**:
   - In `skills/dev-implementation/resources/scripts/proof_workspace.py`, factor the shared worktree plumbing of `proof_worktree()` (`L110-132`) so `proof_worktree(source_wt, name)` retains its exact signature, path `<primary>/.worktrees/<name>-proof`, and spy calls (`manage_worker_pool.link_shared_caches(source_wt, path)`), while adding:
     - `review_worktree(source_wt: Path, name: str, *, sha: str | None = None, seed_caches: bool = False) -> Iterator[ProofWorkspace]`: sanitizes `name` (`re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-") or "review"`), checks `check_disk_budget(primary)` (`ProofBlocked("disk budget")` on `BLOCK`), creates `<primary>/.worktrees/<safe_name>-review-<os.getpid()>` via `git worktree add --detach <path> <target_sha>`, optionally links shared caches, and unconditionally removes/prunes `<path>` in `finally:`.
     - `reset_detached_worktree(wt_path: Path, cache_mounts: tuple[str, ...] = ()) -> None`: runs `git -C <wt_path> checkout --force -- .` and `git -C <wt_path> clean -ffd` (passing `-e <mount>` for any seeded cache symlinks) to restore a byte-clean detached tree at `head_sha` in `< 0.5s`.
   - **Outer `SIGTERM` / `SIGHUP` Controlled Teardown & `PGID` `SIGKILL` Escalation**:
     - Because Python's default `SIGTERM` and `SIGHUP` (`SIG_DFL`) handlers terminate the interpreter in C without executing `finally:` blocks — and `_install_sigterm_forwarder()` (`run_external_review.py:3020-3037,3087`) currently covers only `SIGTERM` inside `_spawn_managed_process()` — replace that narrow hook with an outer context manager `_review_signal_teardown_guard(active_proc_holder)` wrapping the entire `_run_with_candidate_exhaustion()` scope (spanning `review_worktree` creation, `execute()`, `_spawn_managed_process()`, and `pool_mod.acquire()`/`release()`):
       - On the main thread, installs handlers for `signal.SIGTERM` and `getattr(signal, "SIGHUP", None)` (restoring prior handlers in `finally:`).
       - Uses a re-entrancy flag `teardown_in_progress`: on the first `SIGTERM` or `SIGHUP`, kills any live child process group in `active_proc_holder[0]` via `_terminate_process_group(proc)` and raises `SystemExit(128 + signum)`, allowing Python stack unwinding to execute `_execute_candidate`'s `finally:` (`pool_mod.release(owner_id)`) and `review_worktree`'s `finally:` (`git worktree remove --force` + `shutil.rmtree` + `git worktree prune`) deterministically before process exit (ignoring duplicate signals received while `finally:` cleanup is already running).
     - Harden `_terminate_process_group(process)` (`run_external_review.py:1277-1298`) for all timeout (`startup_idle_timeout`, `idle_timeout`, wall-clock `timeout`) and signal-teardown paths:
       - Resolve `pgid = os.getpgid(process.pid)` (falling back to `process.pid`, since all candidates launch with `start_new_session=True`), verify safety via `_is_protected_cmd` / `_process_safety`, and send `os.killpg(pgid, signal.SIGTERM)`.
       - Poll up to `1.0s` checking **both** `process.poll() is not None` **and** whether any descendant in process group `pgid` remains alive (`_pgid_is_alive(pgid)` via `os.killpg(pgid, 0)` — fixing the bug at `L1293-1294` where early exit of a wrapper shell left grandchildren alive with `PPID = 1`). If `process.poll() is None` or `_pgid_is_alive(pgid)` is still `True` after the grace window (or immediately when `force_sigkill=True`), unconditionally call **`os.killpg(pgid, signal.SIGKILL)`**.
   - In `run_external_review.py:_run_with_candidate_exhaustion()`:
     - Open `_review_signal_teardown_guard(active_proc_holder)` and `review_worktree(root, target_slug, sha=sha)` once around the candidate loop (keeping `source_root = root` for writing `build/reviews/*.raw.log`, `principal_review.md`, `review_results.md`, `.devtool/state/review_runtime.json`, and epic heartbeat files).
     - Pass `exec_cwd = review_wt.path` into `_execute_candidate()` and evaluate `before = status_lines(exec_cwd, active_epic)` / `tree_changes(exec_cwd, before, sha, ...)` against `exec_cwd` rather than `source_root`! Concurrent commits or IDE writes on `source_root` never mutate `exec_cwd`.
     - When a candidate inside `exec_cwd` yields `cls.kind == "tree_modified"`:
       - Always write `build/reviews/<slug>_<kind>_attempt<N>_<cli>_<profile>_<sha7>.raw.log` under `source_root` recording `discarded: {cls.reason}`.
       - If `auto_quota` is `True`: call `reset_detached_worktree(exec_cwd, review_wt.cache_mounts)`, append `f"{provider}/{prof_label}: SKIPPED ({cls.reason})"` to `skipped_ledger`, release/mark any `agy` lease, and **continue to the next candidate** (`#2378`).
       - If `auto_quota` is `False` (single-provider `--cli` mode): preserve fail-closed `_handle_stopping_defect()` (`error: reviewer modified working tree (...)`, `exit 2`), while leaving `source_root` clean!
     - If `ProofBlocked("disk budget")` is raised when creating `review_worktree`, print `error: cannot create detached review worktree (disk budget below minimum free floor)` to `stderr` and return `2`.

3. **Live Streaming Log & Provider-Aware Pre-First-Byte `startup_idle_timeout` (`#2378`)**:
   - Thread a concrete `live_log_path = source_root / "build" / "reviews" / f"{slug}_{kind}_attempt{attempt_idx}_{provider}_{prof_label}_{sha[:7]}.live.log"` into `_execute_candidate()` -> `_execute_streaming()` / `_spawn_managed_process()` so partial reviewer output is observable in real time during long reviews and unlinked/superseded cleanly once a final verdict or `.raw.log` is written.
   - **Empirical Pipe-Buffering Classification Across Providers**:
     - **Eager-streaming CLIs (`codex`, `kiro`)**: `codex exec` (`L2137`) prints its startup header and tool/reasoning stream to `stderr` within seconds, and `kiro-cli chat` (`L2112`) streams incremental chunks over `stdout`/`stderr`. Zero pipe bytes after `180.0s` unambiguously indicates a wedged process.
     - **Block- / Turn-buffered CLIs (`claude`, `agy`)**: `claude -p` (`L2092`, default `--output-format text`, whose argv is pinned by `test_run_external_review.py:1320`) buffers `0` stdout and `0` stderr bytes across its entire multi-turn tool-read and extended `high`/`xhigh` thinking loop until the final response is ready (routinely `190s–480s` on large diffs); likewise `agy --sandbox --mode plan` (`L2135`, `L3152`) buffers stdout across multi-minute internal `read_file` tool steps. Applying a blind `180.0s` pipe-byte kill to `claude` or `agy` would terminate healthy deep-thinking reviews prematurely!
   - **Two-Mode Startup Activity Supervision in `_execute_streaming()` (`L1327-1443`)**:
     - Add `startup_idle_timeout: float | None = 180.0` (`--startup-idle-timeout`, `0` disables; bounded by `min(idle_timeout, startup_idle_timeout)` when `idle_timeout > 0`) and an optional `liveness_probe: Callable[[], bool] | None`:
       - For **eager-streaming providers (`codex`, `kiro`)**, `liveness_probe` is `None`: while `not out_chunks and not err_chunks`, `idle_elapsed >= eff_startup_idle` (`180.0s`) terminates the process group (`_terminate_process_group` -> `SIGKILL`) with `startup_stall_timeout: no first output byte after <N>s`.
       - For **buffered providers (`claude`, `agy`)**, pass a lightweight `liveness_probe` polled at most once every `5.0s` while `not out_chunks and not err_chunks`: checks whether (a) descendant PIDs / cumulative CPU time in process group `pgid` (`ps -o pid=,cputime= -g <pgid>`) changed since the previous sample, **or** (b) the provider's active session storage directory advanced its latest file `mtime_ns` (`~/antigravity_homes/<profile>/.gemini/antigravity/brain/` for `agy`; `~/.claude/projects/` for `claude`).
         - If **neither** pipe bytes **nor** `liveness_probe()` activity occurs for `eff_startup_idle` (`180.0s` — a genuinely wedged startup, hung login gate, or frozen daemon as in `#2378`), terminate the `pgid` (`SIGKILL`) at `180.0s` with `startup_stall_timeout` and rotate under `--auto-quota`!
         - Whenever `liveness_probe()` observes active tool execution, CPU progress, or transcript growth, refresh `last_activity[0] = now` (bounded overall by `idle_timeout` [`900.0s` default] if secondary activity later freezes and by wall-clock `timeout` [`1800s` default]), ensuring healthy `4–12 min` `claude -p` and `agy --mode plan` reviews never suffer false kills!
       - Once the first stdout or stderr byte arrives, normal pipe-chunk `idle_timeout` (`900.0s` default) governs the remainder of the stream.

### 2. OAuth `401/403` Preflight, `AGY_ERROR` Stream Classification, Fast Quota Gate & Reset Countdown (`#2335`, `#2336`, `#2367`, `#2167`)

1. **HTTP `401/403` Fail-Closed `NEED_LOGIN` in `scripts/agy_quota.py` (`#2336`)**:
   - In `scripts/agy_quota.py:fetch_claude_quota()` (`L3073-3139`), catch `urllib.error.HTTPError as http_err:` **before** generic `except Exception as e:`:
     - When `http_err.code in (401, 403)`: mark `auth_expired = True`, `is_live = False`, do **not** treat cached `.claude.json` utilization as `ACTIVE`, and return `status = "NEED_LOGIN"`, `remainingCountdown = "Phiên OAuth hết hạn (401/403)"` (keeping non-`401/403` `HTTPError` `5xx`/`429` and network `URLError`/timeout offline fallback behavior unchanged so `test_fetch_claude_quota_offline_fallback` at `tests/test_claude_quota.py:244-282` stays 100% green).
   - Apply the identical `urllib.error.HTTPError` `401/403` -> `status = "NEED_LOGIN"` guard in `fetch_codex_quota()` (`scripts/agy_quota.py:3480-3525`) so expired OpenAI tokens never mask behind `~/.codex/logs_2.sqlite`.

2. **Runtime `_AUTH_PATTERNS` & `AGY_ERROR` Classification (`#2335`, `#2336`, `#2167`)**:
   - Expand `_AUTH_PATTERNS` in `run_external_review.py:2738-2753` with:
     - `r"failed to authenticate"`
     - `r"oauth (?:token|session) (?:has )?expired"`
     - `r"could not be refreshed"`
     - `r"AGY_ERROR[^\n]*(?:auth|login|unauthenticated|401|403|credential|token)"`
   - Expand `_QUOTA_PATTERNS` (`L2705-2725`) and `_MODEL_UNAVAILABLE_PATTERNS` (`L2755-2763`) with explicit `AGY_ERROR` banner patterns (`r"AGY_ERROR[^\n]*(?:quota|exhausted|429|rate[ _-]?limit|capacity)"`, `r"AGY_ERROR[^\n]*(?:model|not recognized|unavailable|not offered)"`).
   - In `classify_review_attempt()` (`L2892-2910`): in addition to checking `err` and short non-zero `out` (`<= 8` lines and `<= 1024` bytes), check explicit structured CLI error banner lines in `out` (lines starting with `AGY_ERROR:`, `Error: Failed to authenticate`, or `API Error: 401`/`403`) whenever `verdict is None and not findings` (even if `code == 0` or `out` exceeds 8 lines), while **never** scanning arbitrary prose paragraphs for `"429"` or `"RESOURCE_EXHAUSTED"` when `len(non_empty_out) > 8` — preserving `tests/test_rpe_review_exhaustion.py:627-657` (`12`-line prose essay discussing `HTTP 429 RESOURCE_EXHAUSTED` remains `bad_review`!).
   - Also add `failed to authenticate` and `oauth (?:token|session) (?:has )?expired` to `scripts/persona_config.py:131-155` (`_MODEL_FAILURE_PATTERNS`) for sibling symmetry.

3. **Fast Pre-Check Candidate Preflight & Quota Reset Time Disclosure (`#2367`)**:
   - Format a concise reset suffix helper `_format_quota_reset_hint(q_data: dict[str, Any], bucket_keys: tuple[str, ...]) -> str` in `run_external_review.py`:
     - Extracts `resetTimeLocal` / `resetTime` and `countdown` / `remainingCountdown` from the failing bucket(s) (or top-level `q_data`) and appends `, resets=<time> (<countdown>)` (or `, resets=<time>`) to `evaluate_provider_quota()` quota-failure `detail` strings (`claude`, `codex`, `kiro`, `agy`) and to pooled `agy` cooldown `exhausted_until` skip lines (`L4179-4180`).
     - **Strict invariant**: `NEED_LOGIN` / `DISABLED` / `binary not found` / `unknown model family` skip details MUST NOT contain the word `"quota"` or `5h_min_fraction` so `lifecycle_runner.py:6444-6475` (`tests/test_rpe_lifecycle_and_docs.py:434-462`) continues routing auth/binary exhaustion to `model_unavailable` (`blocker`) and quota exhaustion to `quota_low` (`quota`).
   - Add `_preflight_has_eligible_candidate(...)` right after the fast dirty-tree, receipt, and `max_rounds` checks in `run_principal()` and `run()` — **before** `check_epic_readiness.py` and `collect_facts()`:
     - Evaluates binary availability on `PATH`, cross-family load-bearing eligibility, and pre-launch `evaluate_provider_quota()` (without acquiring/mutating `agy` pool leases during preflight; checks read-only pool availability/quota). If **zero** candidate `(provider, profile)` pairs are eligible, prints `error: all review provider/profile candidates exhausted (0 verdicts produced):` with the full per-pair `SKIPPED (...)` ledger (including reset times) and returns `EXIT_CANDIDATES_EXHAUSTED` (`3`) in `< 1s` without running multi-minute HLD pytest suites!

### 3. Principal Auto-Base Derivation, Scope-Disclaiming `PASS` Guard & `--new-revision` Epoch (`#2138`, `#2166`, `#2306`)

1. **Auto-Derive Epic Base in `run_principal()` When `base_sha == sha` (`#2138`, `#2166`)**:
   - Add `_derive_epic_parent_base(root: Path, epic_dir: str, fallback_sha: str) -> tuple[str, bool]`:
     - Runs `git -C <root> log --reverse --format=%H -- .devtool/epic/<epic_dir>` to find the earliest commit `<first_epic_commit>` introducing `.devtool/epic/<epic_dir>/`, then resolves `<first_epic_commit>^` via `git rev-parse --verify <first_epic_commit>^`.
     - If `<first_epic_commit>^` exists and differs from `sha`, `run_principal()` promotes `effective_base_sha = <parent_sha>`, logs `info: --base '<base>' resolves to HEAD (<sha[:7]>); auto-derived pre-epic base <parent_sha[:7]> from earliest .devtool/epic/<epic_dir>/ commit` to `stderr`, and computes non-empty epic diffs against `effective_base_sha`!
     - If `<first_epic_commit>` is the repository root commit (no parent, as in unit-test fixtures that commit `demo_epic` in the initial commit!) or no commit history exists for `.devtool/epic/<epic_dir>/`, falls back gracefully to `fallback_sha` with the existing `Non-Interactive Empty-Diff Notice` so all `TestPrincipalReview` tests (`test_run_external_review.py:720-958`) and `test_phase1a_review_and_streaming.py:566-591` continue passing!

2. **Reject Scope-Disclaiming `PASS` Verdicts (`#2138`)**:
   - Define `_SCOPE_DISCLAIMER_RE` matching explicit empty-scope disclaimer clauses when `verdict == "PASS"` and `len(findings) == 0`:
     `re.compile(r"(?:verdict|pass|sign[- ]off)\s+(?:covers|applies\s+to)\s+(?:only\s+)?(?:that|this|the)\s+empty\s+(?:delta|diff)|does\s+not\s+sign\s+off\s+(?:on\s+)?the\s+(?:architecture|design|epic|implementation)|nothing\s+to\s+review\s+in\s+(?:an?\s+)?empty\s+(?:delta|diff)", re.IGNORECASE)`
   - In `classify_review_attempt()` (`L2839-2881`), when `verdict == "PASS"` and `not findings` and `_SCOPE_DISCLAIMER_RE.search(out)` matches, return `AttemptClassification("unparseable_verdict", None, "PASS", [], "scope-disclaiming PASS on empty delta")` instead of `"verdict"`! Under `--auto-quota` with `continue_on_defect` or single-CLI mode, it never records a false `AUTO_PASS_CLEAN` round (while concise `"Verdict: PASS\n"` replies without disclaimer prose pass normally).

3. **`--new-revision` Epoch Archival & Non-Truncating `rounds_in()` (`#2306`)**:
   - Add `--new-revision` to `run_external_review.py run` (valid when `--epic-dir` is provided):
     - Before `_completed_rounds_count()` and `_precompute_delta_inputs()`, `archive_superseded_rounds(review_file: Path) -> int` inspects `review_file` (`principal_review.md` or `review_results.md`):
       - If no active `## Round \d+` headings exist outside code fences, `--new-revision` is a clean no-op (`return 0`).
       - Otherwise, strips fenced code blocks when scanning existing archive headers, extracts every archived revision number via `existing_revs = [int(m.group(1)) for m in re.finditer(r"^### Revision (\d+) — Round \d+$", unfenced_text, re.MULTILINE)]`, and computes **`K = max(existing_revs, default=0) + 1`** (so archiving a 2-round Revision 1 yields `max([1, 1], default=0) + 1 = 2`, never `3`!).
       - Rewrites every active `## Round <M>` heading to `### Revision <K> — Round <M>` inside a single top-of-file `## Superseded Rounds` section placed **immediately below the `# ...` H1 title and above all active `## Round 1` sections**, inserting `- **Archived-At**: <ISO-8601 UTC> (superseded by --new-revision)`.
     - **Preventing `rounds_in()` Truncation on Embedded `## ` Headings**:
       - Define `_SYSTEM_LEVEL2_HEADING_RE = re.compile(r"^##\s+Superseded\s+Rounds(?:\b|$)")`.
       - Update `rounds_in(text)` (`run_external_review.py:2224-2239`) with an `in_active_round: bool` state variable: `re.fullmatch(r"## Round (\d+)", line)` opens a new round (`in_active_round = True`), and **only** `_SYSTEM_LEVEL2_HEADING_RE.match(line)` outside code fences sets `in_active_round = False`! Arbitrary level-2 headings inside a round body (such as `## Summary`, `## Findings`, or `## Notes`) are **never** treated as round terminators and therefore never truncate findings or metadata below them (and `render_round()` continues wrapping raw reviewer prose inside `fence_for(output)`). Update `lifecycle_runner.py` round scanners (`L3219-3222`, `L3309-3312`) with the same `_SYSTEM_LEVEL2_HEADING_RE` boundary.
     - **Downstream compatibility proof**: Because `## Superseded Rounds` sits *before* active `## Round 1` and uses level-3 `### Revision <K> — Round <M>` headings:
       - `rounds_in()` sees `0` active rounds right after `--new-revision`, so the new run starts as **Round 1 (`Scope: full`)** with full `max_rounds = 2` budget!
       - `critic_review._parse_review_rounds()` (`critic_review.py:536-590`), `lifecycle_runner._recorded_review_rounds()` (`lifecycle_runner.py:6391-6406`), and `check_tasks._parse_review_rounds_summary()` (`check_tasks.py:3723-3762`, where `parts[0]` before the first `^##\s+Round\s+(\d+)\b` is skipped!) all read strictly the new revision's rounds while preserving the full historical audit trail in git and on disk!

### 4. Ad-Hoc & `--doc` Artifact Persistence (`#2259`), `--developer-note` Parity & `agy --mode plan` Hygiene (`#2273`)

1. **Ephemeral Artifact Persistence for `--doc` & Ad-Hoc Reviews (`#2259`)**:
   - Update `_finish_verdict()` (`L3852-3890`) and `_stream_adhoc_verdict()` (`L3651-3698`) to pass `out` (raw reviewer output), `err`, `cls` / merged Red-Team fields (`position`, `strongest_objection`, `top_risks`), and `skipped_ledger` into `_stream_adhoc_verdict()`:
     - Writes `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>.raw.log` (full raw reviewer output + provider/model/profile header) and `build/reviews/<safe_slug>_<kind>_adhoc_<sha[:7]>.md` (complete Markdown triage report including Phase A `Position`, `Strongest-Objection`, `Top-3-Risks`, and Phase B `Findings` table) under `source_root / "build" / "reviews"` via atomic temp-file rename.
     - Streams the formatted triage report to `stdout` as today and appends footer lines `Saved raw review log: build/reviews/...` and `Saved triage report: build/reviews/...` (never touching `.devtool/epic/` or `source_root / "principal_review.md"`, keeping `TestPrincipalReviewDocMode` at `test_run_external_review.py:1051-1086` green).

2. **`--developer-note` Plumbing Across All 5 Review Paths (`#2273`)**:
   - Extract helper `_append_developer_note(prompt: str, developer_note: str | None) -> str` appending `\n\n## Developer Special Instructions\n\n{note.strip()}\n` whenever `developer_note` is non-empty, and apply it across all five prompt builders:
     1. `run_principal()` (`--kind principal --epic-dir`),
     2. `run_principal_doc()` (`--kind principal --doc`),
     3. `run()` (`--kind code|epic --epic-dir`),
     4. `run_adhoc_code()` (`--kind code|epic` without `--epic-dir`), and
     5. `run_local()` (`--cli ollama`).

3. **`agy --sandbox --mode plan` Prompt & `--effort` Hygiene (`#2273`)**:
   - Preserve the exact heading `## Mandatory Dynamic Probing Rule` in both `skills/dev-implementation/references/external-review-prompt.md:56` and `skills/principal-review/references/principal-review-prompt.md:43` (pinned by `test_rts_hp_06` at `test_run_external_review.py:1341-1358`), while qualifying the body: when running in a shell-capable sandbox (`claude`, `codex`, `kiro`), execute active read-only probes (`python3 -c`, `git diff`); when running inside a plan-only / no-shell sandbox (`agy --sandbox --mode plan`), perform equivalent line-by-line static file reads and AST/control-flow trace verification using read-only file tools without invoking shell commands.
   - In `run_external_review.py:_build_code_prompt()` / `_render_diff_payload()` (`L1944-1947`), add a plan-mode note when `provider == "agy"` telling the reviewer to inspect truncated files directly with its file-reader tool rather than `git diff` shell commands.
   - In `cli_command("agy", model, thinking_level)` (`L2133-2135`) and `via_ag_run` (`L3152-3163`), append `["--effort", effort]` **only** when `effort and effort != "none"` **and** `not re.search(r"-(?:light|low|medium|high|xhigh|extra-high)$", model_name, re.IGNORECASE)` — supporting non-suffixed effort-capable `agy` models while keeping `"--sandbox --mode plan --model gemini-4-argon-high"` exact for effort-suffixed models (`test_run_external_review.py:796-803`).

### 5. Unbracketed Inline Finding Fallback (`#0050`, `#2167`), `collect_facts()` `Needs:` / `kit_env` Parity (`#2264`, `#2342`) & Skill Docs

1. **Safe Unbracketed Em-Dash Finding Fallback & Delta Format Reminder (`#0050`, `#2167`)**:
   - Alongside bracketed `FINDING` (`run_external_review.py:839-843`) and `_parse_markdown_table_findings()` (`L2285-2377`), add `FINDING_UNBRACKETED` matching lines outside code fences of the form:
     `r"^\s*(?:[-*+]|\d+[.)])?\s*\*{0,2}(Critical|Important|Minor)\*{0,2}(?:\s+[—–-]\s+|\s+)([A-Za-z0-9_./-]+\.[A-Za-z0-9_]+:[^\n—–]+?)\s+[—–]\s+(\S.*)$"`
     - Requires: (a) leading `Critical|Important|Minor` token, (b) an explicit file/artefact path with extension + colon locator (`<path>.<ext>:<locator>`, e.g. `task_04.md:Requirement Analysis §1` or `scripts/foo.py:42`), and (c) a Unicode em-dash `—` or en-dash `–` separator before the problem description!
     - Because generic prose like `- Important context: this is good documentation` has neither `<file>.<ext>:<locator>` nor an `—`/`–` separator, `test_run_external_review.py:695-703` remains 100% immune to false positives!
   - Append a concise 3-line output-format reminder at the end of `delta_round_context()` (`L4651-4803`) reiterating the mandatory Markdown pipe-table or `[Critical|Important|Minor] <file>:<line> — <problem>. Proposed: <fix>` syntax and final `Verdict: PASS | CHANGES REQUIRED` line.

2. **`collect_facts()` `effective_env` (`kit_env`) Normalization, Inherited Env Disclosure & Task `Needs:` Preflight (`#2264`, `#2342`)**:
   - In `run_external_review.py:_build_precheck_env(root: Path, command: list[str] | str)` / `run_gate()` (`L1085-1106,1493-1511`): construct **`effective_env`** by layering `_worktree_storage` command/toolchain/worktree-token environment normalization (matching `run_task_checks.kit_env(root, command)`) onto `dict(os.environ)` (preserving caller-exported overrides while injecting `kit_env`-managed variables), and pass `effective_env` directly into `run_gate()` -> `execute(..., env=effective_env)`.
   - Before executing non-empty `Integration results:` commands in `collect_facts()` (`L1688-1715`):
     - Compute `effective_env = _build_precheck_env(root, spec.command)` **first**!
     - Inspect DB/port/endpoint keys in `effective_env` matching `r"(?:^|_)(?:DB|DATABASE|POSTGRES|REDIS|PORT|HOST|URL|DSN)(?:_|$)"` (redacting values of any key containing `URL`, `DSN`, `TOKEN`, `SECRET`, `KEY`, `PASS` to `<set>`) and print one concise diagnostic line to `stderr` (`info: [Pre-check env] effective: DATABASE_URL=<set>, PORT=5432` or `none`) so shared-DB hazards are immediately visible (`#2264`).
     - Validate **both** HLD `spec.needs` and task-level `Verification` `Needs:` variables against **`effective_env`** (`bool(effective_env.get(var, "").strip())`), **not** raw `os.environ` — preventing false `PreconditionFailedError` failures when a variable is automatically populated by `kit_env` / `_worktree_storage`! Task-table scanning reads `.devtool/epic/<epic_dir>/task_*.md` via `task_contract.parse_verification_table()` (skipping gracefully when no `task_*.md` files exist in minimal unit-test fixtures), collects the union of `Needs` variables from non-`C2` (`# tier: C2` excluded) verification rows, subtracts variables belonging exclusively to `spec.live` HLD commands, and raises `PreconditionFailedError("missing required task Needs env variable(s): ...")` before spawning pytest when any required variable is absent/empty in `effective_env` (`#2342`).
   - Document required `Needs:` / `Verification Environment` exports and pinned-provider `5H` reset wait options in `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, and `skills/dev-implementation/SKILL.md`.

## Concurrency, Locking, and Pinned Existing-Test Audit

### 1. Concurrency & Check-Then-Act Audit

- **PID-salted detached review worktrees**: Naming `<primary>/.worktrees/<safe_slug>-review-<os.getpid()>` prevents two concurrent `run_external_review.py` processes (e.g., an ad-hoc `--doc` review alongside an epic code review, or two epics reviewed simultaneously) from sharing or deleting each other's temporary worktree; `proof_workspace._replace_stale()` touches only the current PID's path, and `git worktree prune` runs only after `git worktree remove --force <own_path>`.
- **Verdict & raw-log writeback isolation**: Candidate CLIs execute with `cwd = review_wt.path` and zero write requirement on `source_root`. Only the parent `run_external_review.py` process writes `build/reviews/*.raw.log`, `principal_review.md`, `review_results.md`, and `.devtool/state/review_runtime.json` on `source_root` via atomic temp-file write + `os.replace()`.
- **Pooled `agy` lease ordering & signal-safe unwinding**: `agy_profile_pool.acquire()` (`$REAL_HOME/.d3nexus/agy_profile_leases.json` under `fcntl.flock`) is acquired per candidate attempt *inside* the `_review_signal_teardown_guard` + `review_worktree` context and released in its inner `finally:` block *before* `reset_detached_worktree()` or `review_worktree` teardown. Converting `SIGTERM` and `SIGHUP` into `SystemExit(128 + signum)` after `_terminate_process_group(proc)` (`SIGTERM` -> `1.0s` -> `os.killpg(pgid, signal.SIGKILL)` while `os.killpg(pgid, 0)` shows any live member) guarantees zero leaked profile leases, zero orphaned `PPID = 1` grandchild processes, and zero stranded `.worktrees/*-review-*` directories on `startup_stall_timeout`, `idle_stall_timeout`, `tree_modified`, `KeyboardInterrupt`, `SIGTERM`, or `SIGHUP`.
- **Worst-case numeric bounds**:
  - **Pre-first-byte stall bound**: With `startup_idle_timeout = 180.0s` (`min(idle_timeout, 180.0)` when `idle_timeout > 0`), worst-case latency across `P` genuinely unresponsive pool profiles/CLIs (zero pipe bytes **and** zero `liveness_probe` child/transcript activity) before failing over to a healthy provider is `P * 180.0s` (`360s` for `P = 2`, down from `2 * 900s = 1800s`, a `5x` worst-case reduction), while active buffered `claude -p` / `agy --mode plan` reviews advancing child tool calls or transcript `mtime` continue up to `idle_timeout` (`900.0s`) / wall-clock `timeout` (`1800s`) without false termination.
  - **Disk safety floor**: `review_worktree` calls `_worktree_storage.check_disk_budget(primary)` before `git worktree add --detach`, failing closed when free disk is `< D3NEXUS_DISK_MIN_GB` (`5.0 GiB` default). A detached git worktree without copied build artifacts consumes `< 50 MiB` of working-tree checkout space (`< 1%` of the `5.0 GiB` floor).

### 2. Pinned Existing-Test Audit

| Existing Suite & Anchor | Pinned Assertion | Compatibility / Planned `(amend)` |
|---|---|---|
| `skills/dev-implementation/resources/scripts/test_run_external_review.py:396-410` (`test_vth_fr_06`) | Missing CLI exits `3` (`"claude/default: SKIPPED (binary not found on PATH)"`); dirty `README.md` exits `2` (`assertIn("commit or stash your changes before a review", err)`). | **Preserved**: Dirty check runs before candidate preflight and keeps exact prefix `"commit or stash your changes before a review"` before `: \n  - ...`. |
| `skills/dev-implementation/resources/scripts/test_run_external_review.py:411-422` (`test_vth_fr_07`) | Single-CLI `--cli codex` `mode="modify"` exits `2`, records `"tree modified"` and `"DEMO-created.txt"` in `build/reviews/*_attempt*.raw.log`, and `L416` currently asserts `self.assertTrue((self.root / "DEMO-created.txt").exists())`. | **1-line authorized `(amend)` at `L416`**: Update `assertTrue` to `assertFalse` because detached `review_worktree` now isolates `self.root` from rogue reviewer file creation while keeping `code == 2` and `.raw.log` assertions intact. |
| `skills/dev-implementation/resources/scripts/test_run_external_review.py:695-703` | `parse_findings("Verdict: PASS\n- Important context: this is good documentation\n", "PASS") == []`. | **Preserved**: `FINDING_UNBRACKETED` requires `<path>.<ext>:<locator>` + `—`/`–`. |
| `skills/dev-implementation/resources/scripts/test_run_external_review.py:720-958` (`TestPrincipalReview`) | Commits `demo_epic` on `main` in initial setup (`--base main` == `HEAD`); `test_agy_principal_review_recorded` (`L796-803`) pins `"--sandbox --mode plan --model gemini-4-argon-high"`; `test_srs_fr_01` (`L927-958`) pins readiness `R5 FAIL` -> `exit 2`. | **Preserved**: `_derive_epic_parent_base` derives parent commit when one exists and falls back to `HEAD` on root-commit fixtures; `gemini-4-argon-high` ends with `-high` so `--effort` is omitted; `self.install("claude")` passes fast candidate preflight so readiness `R5 FAIL` runs and exits `2`. |
| `skills/dev-implementation/resources/scripts/test_run_external_review.py:1051-1086,1341-1358` | `--doc` mode creates no `principal_review.md` in `root` or `.devtool/epic/`; both prompt templates contain `"Mandatory Dynamic Probing Rule"`. | **Preserved**: `--doc` artifacts write strictly under `build/reviews/`; heading `"## Mandatory Dynamic Probing Rule"` is kept verbatim. |
| `tests/test_phase1a_review_and_streaming.py:566-591` | `["run", "--epic-dir", "demo", "--base", "HEAD", "--cli", "codex"]` (`--kind code`) with `"Verdict: PASS\n"` exits `0` with empty-base stderr warning. | **Preserved**: Auto-base derivation is scoped to `--kind principal`, and concise `"Verdict: PASS\n"` without scope-disclaiming prose passes `_SCOPE_DISCLAIMER_RE`. |
| `tests/test_rpe_review_exhaustion.py:532-693,990-1025` & `tests/test_rpe_lifecycle_and_docs.py:380-503` | `12`-line prose essay mentioning `HTTP 429 RESOURCE_EXHAUSTED` stays `bad_review` (`exit 2`); `NEED_LOGIN` / `binary not found` lines must NOT match `lifecycle_runner.py` quota regex; quota failures start with `"quota:"`. | **Preserved**: `stdout` banner matching checks only structured `AGY_ERROR:` / `Failed to authenticate` banners when `> 8` lines; reset hints append only to `"quota: ..."` lines. |
| `tests/test_claude_quota.py:208-282` | Live HTTP `200` -> `ACTIVE`; offline `get_claude_oauth_token -> (None, None, False)` -> `NEED_LOGIN` with cached fractions preserved. | **Preserved**: Only `HTTPError` `401`/`403` overrides cached `ACTIVE` to `NEED_LOGIN`. |
| `tests/test_bookkeeping_paths.py:76-126` & `tests/test_vlh_review_dirty_check_integration.py` | Symmetry between `run_external_review.blocking_changes` and `verify_polyglot_registry._check_clean_working_tree`. | **Preserved**: Both call `_bookkeeping_paths.is_append_only_gate_ledger_change(root)`. |
| `tests/test_phase2a_validator_parity.py:259-299` & `tests/test_v142_review_contracts_and_title.py:177-236` | Explicit HLD `(needs: ...)` raises `PreconditionFailedError` while `(live, needs: ...)` skips cleanly when unset, even with zero `task_*.md` files. | **Preserved**: Task-table `Needs:` scan tolerates zero `task_*.md` files and excludes `# tier: C2` and `live`-only variables. |

## Verification Strategy

1. **Detached Review Worktree, Signal/PGID Teardown, Provider-Aware Startup Timeout & Bookkeeping Symmetry (`tests/test_erif_worktree_and_bookkeeping_integration.py`)**:
   - Concurrent commit advancing `HEAD` on `source_wt` mid-review completes cleanly and records verdict onto `source_wt` (`#2139`, `#2143`, `#2166`).
   - Rogue candidate creating `:memory:/` inside `review_worktree` leaves `source_wt` 100% clean, logs `.raw.log`, resets `review_worktree`, and rotates to the next provider under `--auto-quota` while exiting `2` in single-CLI mode (`#2378`).
   - **Signal & `PGID` `SIGKILL` hygiene**:
     - Delivering `SIGTERM` and `SIGHUP` to a live `run_external_review.py` subprocess while a candidate (with a spawned grandchild process) holds an `agy` lease inside `review_worktree` kills the entire child `pgid` (`0` surviving grandchildren), releases the `agy` lease in `agy_profile_leases.json`, removes `<slug>-review-<pid>` cleanly, and exits `128 + signum`.
     - On `startup_idle_timeout` / `idle_timeout`, when a wrapper process exits immediately on `SIGTERM` leaving a `SIG_IGN`-`SIGTERM` grandchild in the same `pgid`, `_terminate_process_group()` detects `os.killpg(pgid, 0)` and reaps the grandchild via `os.killpg(pgid, signal.SIGKILL)` (`0` orphaned `PPID = 1` survivors).
   - **Provider-aware `startup_idle_timeout` (`streaming` vs `buffered`)**:
     - Eager-streaming candidate (`codex`/`kiro`) emitting `0` pipe bytes is killed at `--startup-idle-timeout` (`e.g. 0.5s` in test) while `live_log_path` streams active chunks (`#2378`).
     - Buffered candidate (`claude`/`agy`) emitting `0` pipe bytes past `startup_idle_timeout` (`e.g. 0.4s` in test) **survives and completes cleanly** when its `liveness_probe` sees transcript/brain `mtime` or child-process activity advancing, **and** is killed with `startup_stall_timeout` when **both** pipe bytes and `liveness_probe` activity remain frozen.
   - **`HEAD -> INDEX -> WORKTREE` ledger symmetry**:
     - Unstaged or staged append-only `.devtool/GATE_LEDGER.md` table rows pass both `blocking_changes()` and `verify_polyglot_registry._check_clean_working_tree()`.
     - Partially staged `.devtool/GATE_LEDGER.md` where the staging index (`git add`) modified or deleted an existing `HEAD` row — even when a valid row was subsequently appended in the working tree — returns `False` from `is_append_only_gate_ledger_change(root)`, exits `2`, and prints `.devtool/GATE_LEDGER.md` in the dirty file list (`#2355`).
2. **OAuth `401/403` Failover, `AGY_ERROR`, Fast Preflight & Reset Countdown (`tests/test_erif_oauth_and_quota_preflight_integration.py`)**:
   - Mocked `HTTPError(401)` and `HTTPError(403)` in `fetch_claude_quota()` and `fetch_codex_quota()` return `status == "NEED_LOGIN"` (`isLive is False`) despite `.claude.json` cached utilization, while `URLError` offline fallback remains unchanged (`#2336`).
   - Runtime `"Failed to authenticate: OAuth session expired and could not be refreshed"` and `AGY_ERROR: quota exhausted` rotate cleanly under `--auto-quota` (`#2335`, `#2167`).
   - Zero-eligible-candidate run exits `3` *before* invoking `collect_facts()` / `check_epic_readiness.py` and prints `resets=` + countdown on quota-skipped entries while keeping `NEED_LOGIN` entries `blocker`-classified (`#2367`).
3. **Auto-Base, Scope-Disclaimer Guard, Non-Truncating `rounds_in()` & `--new-revision` (`tests/test_erif_scope_and_revision_integration.py`)**:
   - `--kind principal --base main` on an epic committed directly onto `main` after an initial base commit auto-derives `effective_base_sha = <base_commit>` and produces a non-empty diff (`#2138`, `#2166`).
   - Scope-disclaiming `"This verdict covers that empty delta only; it does not sign off the architecture.\nVerdict: PASS"` is rejected as `unparseable_verdict` (`exit 2`), never `AUTO_PASS_CLEAN` (`#2138`).
   - `--new-revision` archives 2 completed rounds (`Round 1` and `Round 2`) into top-of-file `## Superseded Rounds` (`### Revision 1 — Round 1` and `### Revision 1 — Round 2`), restarts at `## Round 1` (`Scope: full`), and a **second** `--new-revision` after 2 more rounds computes `K = max([1, 1]) + 1 = 2` (`### Revision 2 — Round 1/2`, never jumping to `Revision 3`!), while `rounds_in()` preserves any non-system `## Summary` / `## Findings` headings inside an active round body without truncating subsequent finding rows and `critic_review._parse_review_rounds()`, `lifecycle_runner._recorded_review_rounds()`, and `check_tasks._parse_review_rounds_summary()` all read strictly the active revision (`#2306`).
4. **Ad-Hoc Persistence, `--developer-note`, Plan-Mode Prompts, Em-Dash Parser & `effective_env` `Needs:` Preflight (`tests/test_erif_prompts_parser_and_env_integration.py` + `tests/test_erif_e2e_acceptance_integration.py`)**:
   - `--kind principal --doc` and ad-hoc code review write both `.raw.log` and `.md` under `build/reviews/` (`#2259`).
   - `--developer-note` appears in captured prompts across all 5 review modes, `agy` prompts include plan-mode static-read guidance without shell-only mandates, and `cli_command("agy")` emits `--effort` only for non-suffixed effort-capable models (`#2273`).
   - `parse_findings()` parses unbracketed `Important task_04.md:Requirement Analysis §1 — defect` while returning `[]` on `- Important context: this is good documentation`, and `delta_round_context()` ends with the output-format reminder (`#0050`, `#2167`).
   - `collect_facts()` builds `effective_env` (`os.environ` + `_worktree_storage` / `kit_env`), discloses redacted effective DB/port env vars, **passes** when a non-`C2` task `Verification` `Needs:` variable (such as `PYTHONPATH` or a worktree token injected by `kit_env`) is absent from raw `os.environ` but present in `effective_env`, and fails fast with `PreconditionFailedError` when a required non-`C2` `Needs:` variable is missing from `effective_env` (`#2264`, `#2342`).
   - `scripts/verify.sh` Section `"53"` executes all new integration suites cleanly alongside `verify.sh --static-only`.

## Risks and Dependencies

- **Disk-budget contention during parallel multi-repo runs**: Creating a detached review worktree requires `>= 5.0 GiB` free disk (`D3NEXUS_DISK_MIN_GB`). Reusing `proof_workspace.py` `check_disk_budget()` and deterministic `finally:` teardown ensures zero orphaned `.worktrees/*-review-*` directories even on crashes or signals.
- **Boundary with Sub-Epic C1b (`C-B3-05` + `C-B3-06`)**: Suppressing `--effort` in `scripts/persona_config.py:build_dispatch_argv()` (`#2039`, which requires coordinated updates across 7 existing `test_fpg_*` / `test_lifecycle_runner` suites) and `agy_dispatch.py` process-tree supervision (`#2428`) are intentionally reserved for Sub-Epic C1b so C1a and C1b remain file-disjoint.
- **Post-merge observation closure**: Upon Stage 4 local merge of `external_review_isolation_and_failover` into `main`, close Observations `0050, 2138, 2139, 2143, 2166, 2167, 2259, 2264, 2273, 2306, 2335, 2336, 2342, 2355, 2367, 2378` via `./bin/d3nexus obs-close`.

## Non-Goals

- Changing `persona_config.build_dispatch_argv()` or `agy_dispatch.py` worker process-group supervision (`#2039`, `#2056`, `#2428`), which belong to Sub-Epic C1b (`dispatch_supervision_pool_and_full_auto_safety`).
- Modifying `manage_worker_pool.py` slot merging, non-blocking observation sweeps (`#2363`, `#2414`), or Full Auto `log-decision` `pivot_counts` (`#2360`, `#2361`), which also belong to Sub-Epic C1b.
- Replacing external provider CLIs with direct HTTP SDK calls; reviews continue invoking installed provider CLIs inside isolated detached worktrees.

## Shipped Announcement

Independent design and code reviews now run inside an isolated snapshot of the exact commit under review, so parallel commits on your working branch or stray files created by a sandboxed model never discard a completed round or dirty your checkout. Expired provider sessions and unresponsive profiles fail over quickly to the next eligible reviewer, and when every provider is out of quota the runner stops upfront before running long test suites and tells you when each quota window resets. Standalone document and ad-hoc branch reviews now save their full raw output and triage report for later inspection, and substantially redesigned features can archive earlier review rounds cleanly and start a fresh two-round review cycle.

# Fix plan: cross-model review round 3

## Fix plan: cross-model review round 3, findings 1, 2 and 3

Status: PLANNED. The plan reads the code at `cd88382e` (HEAD `3d9fe7e3` only adds the review record) against base `main`. Halt criteria: none.

### Files and functions this plan edits

| File | Symbol | Change | Commit |
|---|---|---|---|
| `scripts/agy_dispatch.py` | `_join_threads` | new helper | 1 |
| | `_execute_launch` | move every post-spawn statement into the teardown `try`, and the pure setup above the spawn | 1, 2 |
| | `import json` | new import | 2 |
| | `_TRANSCRIPT_HEAD_SLACK_BYTES`, `_prompt_key`, `_record_user_text`, `_transcript_carries_prompt` | new | 2 |
| | `_transcript_dir_mentions_cwd` | deleted (its only caller is replaced) | 2 |
| | `_transcript_roots`, `_transcript_baseline`, `_transcript_liveness_snapshot` | attribute a transcript by the dispatch prompt, read each transcript once | 2 |
| | `_REVIEW_DELTA_LINE_RE`, `_WORKER_POOL_LOCK`, `_load_worker_pool`, `_render_review_delta`, `_attach_review_delta` | new | 3 |
| | `run_on_pool` | attach the review delta to read-only prompts | 3 |
| `skills/dev-implementation/resources/scripts/manage_worker_pool.py` | `import hashlib` | new import | 3 |
| | `REVIEW_DELTA_MAX_PATCH_BYTES`, `_review_delta_pathspecs`, `review_delta` | new | 3 |
| | `triage_fix_slot` | uses `_review_delta_pathspecs` (no behaviour change) | 3 |
| `scripts/resume_context.py` | `_REVIEW_DELTA_TOKEN_RE`, `_review_delta_line` | new | 3 |
| | `emit_handoff_prompt` | new keyword-only `delta_base`; agy `task-reviewer` Pass 1 and Pass 2 texts | 3 |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `_REVIEW_DELTA_MARK` | new constant | 3 |
| | `LifecycleRunner._render_role_contract_brief` | new keyword `delta_base`, forwarded | 3 |
| | `LifecycleRunner._build_task_reviewer_prompt` | new keyword `pre_task_sha`; agy Pass 2 scope line | 3 |
| | `LifecycleRunner._execute_single_task` | passes `pre_task_sha` | 3 |
| `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | 2 helpers, 6 new tests, 4 transcript tests updated | | 1, 2 |
| `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | imports, 2 helpers, 8 new tests | | 3 |

Not touched: `scripts/_process_safety.py`, `scripts/dev_config.py`, `scripts/persona_config.py`, the HLD, the BDD suite, `.agents/quality/**`, `shared-contracts/`, any skill or reference document, and every test file that existed before the epic.

### 1. Verdicts

#### Finding 1 — Valid

**Evidence.** In `scripts/agy_dispatch.py`:
- the spawn is at `:1212-1241`;
- the pure setup is at `:1243-1263`;
- the three pipe threads start at `:1265-1273`, outside the `try` that opens at `:1279`;
- only that `try` has the teardown: `except BaseException` at `:1474-1481`, and `finally: active_proc_holder[0] = None` at `:1482-1483`.

When `threading.Thread.start()` raises `RuntimeError: can't start new thread`, nothing ends the tree. Every caller then frees ownership in its own `finally`:
- `_dispatch_direct_non_pool` calls `_restore_worker_signal_handlers` at `:1704-1706`, which reaches `_SUPERVISOR.release` at `:719-724`. That call discards the worker without waiting, because it was never `claimed`.
- `_dispatch_direct_agy_locked` then unlocks the host lock at `:2271-2276`.
- `_run_leased_attempt` releases the lease at `:2091-2092`.

`holder[0]` also keeps the live `Popen`, but the registry no longer lists it, so a later stop signal does not reap the tree either.

**The reviewer's probe** (raw log lines 14886-14899): `early-reader-failure … alive-before-release True`, then `alive-after-supervisor-release True registered-workers 0`. My reading of the code agrees with it line for line.

**Governing lines:**
- HLD `dispatch_supervision_pool_and_full_auto_safety.md:147`: reap the tree "before releasing locks/leases".
- Design `2026-12-18-…-design.md:93-94`: `WATCH` leads to `REAP`.
- task_03 Decisions Already Made `:129`: unlock "strictly *after* child reaping completes". `:131`: the warning goes out "*before* releasing the pool lease or direct-`agy` host lock".
- BDD DSPF-FR-03 (c), `bdd_scenarios.md:150-153`: the warning is recorded "before releasing ownership".

**Origin.** On `main`, `_execute_launch` had no teardown at all: its `try` held only `except subprocess.TimeoutExpired` and `finally`, and the threads also started outside it. The orphan therefore predates the epic. The epic added the reap-before-release contract and the `except BaseException` teardown (round 2, `251416e2`), but left the setup outside it.

**What a user sees today.** The trigger is rare: thread or memory exhaustion, which the kit's host-contention and OOM work shows does happen on busy hosts. When it fires:
- an agy, claude, codex or kiro worker keeps running unsupervised after its pool lease or `agy-direct-<host>.lock` is freed;
- the next dispatch can take the same profile, which puts two sessions on one account, or the same slot.

#### Finding 2 — Valid

**Evidence.**
- `scripts/agy_dispatch.py:994` uses `any(needle in chunk for needle in needles)`. It reads up to 16 KiB of up to eight files per conversation (`:975-993`). The needles are the raw and resolved cwd (`:1009-1011`).
  - The reviewer's probe (raw log lines 14800-14812) credited `/work/repo-other` and `/work/repo/.worktrees/sibling` to `/work/repo`.
  - A path-boundary match would not help: the nested sibling names `/work/repo/` with a `/` after it, and sibling briefs name the epic worktree path verbatim.
- The Claude branch (`:1082-1092`) reads no content. Every new `.jsonl` in `projects/<encoded cwd>` counts. That includes:
  - another session in the same directory: two planners dispatched in parallel into the epic worktree (round 2 did exactly this), or a `/clear` in the Orchestrator's own session;
  - lossy-encoding collisions, such as `/a/b_c` and `/a/b-c`.

**What the transcripts hold.** I inspected real transcripts on this host read-only. Totals: 3,990 agy CLI conversations; 1,162 first records surveyed; the brain files of 117 conversations scanned.
- **Claude Code** writes a structured `cwd` on `user`, `assistant` and `attachment` records, but not on the first `queue-operation` record. The prompt is in `queue-operation.content` and in `user.message.content`.
- **agy CLI** writes no cwd field anywhere in `brain/<conv>/.system_generated/logs/*.jsonl`. There are no `cwd`, `workspace` or `dir` keys in records or tool arguments, in 117 conversations.
  - The workspace is only in `conversations/<conv>.db` (SQLite) table `trajectory_metadata_blob`, as a `file://` URI inside an undocumented protobuf.
  - The first record is `{"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "<USER_REQUEST>\n<prompt>\n…"}` in 2,920 of 2,933 conversations. The other 13 open with a `SYSTEM_MESSAGE` and then the user input.
  - `transcript.jsonl` truncates that content to about 4 KiB (720 of 1,162 carry `truncated_fields: ["content"]`, keeping head and tail).
  - `transcript_full.jsonl` keeps it whole: 0 of 360 truncated, the longest 153,447 characters. Both files exist in every CLI conversation.

**Governing lines:**
- HLD `:147`: "invocation-attributed `agy`/`claude` transcript mtimes".
- Design `:169-170`.
- task_03 Decisions Already Made `:134`: "attributed post-spawn `agy` `brain/<conv_id>/` (mentioning `str(cwd)`) or `.claude/projects/<encoded_cwd>` mtime growth".
- LCD-2 (HLD `:180-183`): bounded, at most 25 ms per probe.

**Origin.** Came with this epic: `main` has no transcript probing (`git show main:scripts/agy_dispatch.py` has no `_transcript_*`).

**What a user sees today.** Both errors happen:
- a hung worker stays alive until its hard `timeout_seconds` while a sibling session (a parallel slot, the Orchestrator, a user agy session under the same `HOME`) keeps writing;
- a quiet, healthy agy worker whose prompt never names its cwd (most `--emit-prompt brief` briefs) gets no credit from its own transcript, and dies at `idle_timeout` if its pipes, CPU and cwd are also quiet.

**Decision on the structured field.** A cwd comparison cannot separate two sessions in one directory, and agy has no cwd field to compare at all. So both formats are attributed by the invocation itself: a transcript belongs to the dispatch when its opening user input carries this dispatch's prompt (the exact `stdin_text`).
- **Path normalisation.** The comparison involves no paths, so `/tmp` against `/private/tmp`, a trailing slash, and letter case on APFS cannot matter. Paths are still used only to locate roots, as today:
  - the Claude project directory is listed under both the raw and the resolved encodings (`:1009-1024`);
  - on case-insensitive APFS, opening `projects/<encoded>` with different letter case reaches the same directory.
- **Whitespace.** The text is compared after collapsing every whitespace run, which allows for surrounding wrappers such as `<USER_REQUEST>` and for trailing newlines.
- **A transcript without such a record is never credited.** This covers an IDE-format brain directory without `transcript_full.jsonl`, and a session whose records hold no user text before the model's first record.
- **A transcript still being written** (no complete user record yet) is undecided. It is re-read at the next probe and gets no credit until then.

**Frozen decision.**
- The HLD invariant, "invocation-attributed", is kept and now holds exactly.
- task_03 `:134` names where transcripts are looked for: post-spawn `brain/<conv_id>/` and `.claude/projects/<encoded_cwd>`. Both stay.
- Its parenthetical test "(mentioning `str(cwd)`)" is the mechanism finding 2 proves wrong. Any fix of the finding, the reviewer's own included, replaces it.
- Role 1.0 authorised fixing this finding. I therefore treat this as the fix it authorised, not as a change to a frozen decision. If Role 1.0 reads it otherwise, Convergence Options F2-B keeps the cwd mention as an extra condition, at the cost of error 2.

#### Finding 3 — Valid

**Evidence.**
- `lifecycle_runner.py:3120-3127` drops the shell checks for agy but keeps "inspect ONLY `git diff {sha_ref}`".
- The role header the runner prepends (`:3084-3090`, from `emit_handoff_prompt`) says, for agy Pass 2 (`resume_context.py:4078-4086` and `:4103-4108`):
  - "zero shell commands — `agy --sandbox --mode plan` forbids shell execution";
  - "the pre-attached Fix Pass 1 delta (`git diff {sha_ref}`)".
- Nothing is attached anywhere:
  - `_dispatch_persona` sends `rev_prompt` as is (`:3482-3502`);
  - `_dispatch_via_pool` writes it unchanged to `prompt.txt` (`:1161-1166`);
  - `--emit-prompt brief` prints only the text.
- The reviewer confirmed this with prompt and dispatch inspection (raw log line 15006).
- **Pass 1 has the same defect.** For agy it ends with `_COLD_DIFF_RULE` "…read the diff." (`resume_context.py:4073`), with no diff and no shell. `_COLD_DIFF_RULE` must stay: `tests/test_vint_reports_and_briefs_integration.py:602-624` pins it in every reviewer brief.
- The kit-default reviewer is agy: `personas.default.json`, `ai_architect_reviewer` → `argon` → `cli: agy`. Every default install therefore runs this path.

**Governing lines:**
- HLD `:41` (#0025): "`agy --sandbox --mode plan` reviewers receive shell commands their sandbox blocks".
- Design `:49` and `:205`.
- task_05 Decisions Already Made `:125`.
- BDD DSPF-HP-05 (`bdd_scenarios.md:35-38`): the agy reviewer brief carries "zero shell commands".

**Origin.** Came with this epic (task_05, `cbc98d9d`):
- the agy branch, the "pre-attached" claim and the agy scope line are new;
- on `main` every Pass 2 brief asked for `git diff` plus two shell checks, so the shell contradiction predates the epic, and the epic left the `git diff` part in place.

**What a user sees today.** Every agy Pass 2 (and Pass 1) review, from the runner and from `--emit-prompt brief`, is asked to judge a delta it cannot see. Its verdict then rests on whatever files it opens on its own, not on the fix.

**Decision.**
- **Where the delta lives.** Only in the reviewer's prompt (stdin). The brief carries one marker line. `run_on_pool` (the engine of `dev_config.py dispatch`, of `dispatch-wave` children and of the runner's agy dispatch) computes the delta at dispatch, in the dispatch `cwd`, which is the slot under review, and inserts it under the marker.
  - No file is written, so the slot and the epic tree stay clean.
  - Nobody has to remove anything. `git write-tree` leaves unreachable tree objects for `git gc`, exactly as `triage-fix` and the runner's own Pass 1 capture already do.
  - The Orchestrator never sees source or test changes, because `--emit-prompt brief` prints only the marker. This keeps the CRITICAL_RULES §8 boundary for Role 2.2, and the `bounded_diff: null` rule for `HIGH_RISK`.
- **Binding.** The inserted section names:
  - `git diff <base> <head_tree>` and the worktree;
  - the HEAD SHA;
  - the patch size and its sha256.

  `head_tree` comes from `manage_worker_pool.capture_slot_tree_sha`, with the same exclusions and pathspecs `triage-fix` uses. `base` is `pass1_tree_sha` for Pass 2. For Pass 1 it is the runner's `pre_task_sha`, or, from the CLI, `git merge-base HEAD epic/<slug>`.
- **A very large delta.** Above `REVIEW_DELTA_MAX_PATCH_BYTES = 100_000` bytes, the section lists every changed file (`git diff --name-status`), states the patch size, and tells the reviewer to read those files in full; no patch is attached. The cap keeps a kit prompt under the 153 KB that agy is shown to keep whole in `transcript_full.jsonl` (finding 2).
- **Truthful texts.**
  - A brief with no usable base says "none can be attached".
  - A dispatch that cannot compute the delta inserts "No diff is attached: …" with the reason.
  - The marker line itself tells the reviewer what to read if no diff follows it.
  - Only read-only dispatches are expanded.
  - claude, codex and kiro briefs are unchanged: those CLIs can run `git diff`.

### 2. Edits

#### Commit 1 — finding 1 (`scripts/agy_dispatch.py`)

**E1.** Directly after `_start_stdin_writer` (which ends at `:1161`), add:

```python
def _join_threads(*waits: tuple[threading.Thread | None, float]) -> None:
    """Join each started I/O thread for at most its own number of seconds."""
    for thread, seconds in waits:
        if thread is not None:
            thread.join(timeout=seconds)
```

**E2.** In `_execute_launch`, replace everything from `use_stdin_pipe = bool(stdin_text)` (`:1204`) through the `try:` at `:1279` with the code below. The old `try` body, from `if eff_idle is None and eff_min_disk is None:` (`:1280`) to `return int(proc.returncode or 0), …` (`:1459`), follows unchanged, with its current indentation.

```python
    use_stdin_pipe = bool(stdin_text)
    eff_idle = _resolve_idle_timeout(idle_timeout_seconds, env)
    eff_min_disk = _resolve_min_free_disk_gb(min_free_disk_gb, env)
    transcript_baseline = (
        _transcript_baseline(cwd, env=env, profile=profile, real_home=real_home)
        if eff_idle is not None
        else None
    )
    out_chunks: list[str] = []
    err_chunks: list[str] = []
    activity_lock = threading.Lock()
    init_mono = time.monotonic()
    last_activity = [init_mono]
    last_pipe_activity = [init_mono]
    first_activity_seen = [False]

    def _touch_pipe_activity() -> None:
        now_t = time.monotonic()
        with activity_lock:
            last_activity[0] = now_t
            last_pipe_activity[0] = now_t
            first_activity_seen[0] = True

    def _touch_liveness_activity() -> None:
        now_t = time.monotonic()
        with activity_lock:
            last_activity[0] = now_t
            first_activity_seen[0] = True

    stdin_thread: threading.Thread | None = None
    out_thread: threading.Thread | None = None
    err_thread: threading.Thread | None = None
    spawn_wall_ns = time.time_ns()
    <the spawn try/except block, :1212-1241, exactly as it is>

    # Every statement after the spawn runs in this try, so no failure here outlives the tree.
    try:
        if use_stdin_pipe:
            stdin_thread = _start_stdin_writer(proc.stdin, stdin_text)
        out_thread = _start_pipe_reader(
            proc.stdout, "stdout", out_chunks, log_stream, _touch_pipe_activity
        )
        err_thread = _start_pipe_reader(
            proc.stderr, "stderr", err_chunks, log_stream, _touch_pipe_activity
        )
        with activity_lock:
            if not first_activity_seen[0]:
                now_t = time.monotonic()
                last_activity[0] = now_t
                last_pipe_activity[0] = now_t
        if eff_idle is None and eff_min_disk is None:
            ...the old try body from :1281 on, unchanged...
```

Nothing of `:1243-1278` remains below the spawn.

**E3.** In `except subprocess.TimeoutExpired:` (`:1460-1473`), replace the three lines from `if stdin_thread is not None:` through `err_thread.join(timeout=1.0)` with:

```python
        _join_threads((stdin_thread, 0.5), (out_thread, 1.0), (err_thread, 1.0))
```

**E4.** Replace `except BaseException:` and its body (`:1474-1481`) with:

```python
    except BaseException:
        # An error in this thread (a pipe thread that cannot start included), or SystemExit or
        # KeyboardInterrupt from the supervisor on the main thread: end the tree before the
        # caller frees its lease or host lock.
        if not supervised.claimed:
            _terminate_process_group(
                proc, log_stream=log_stream, warnings_sink=teardown_warnings
            )
            _join_threads((stdin_thread, 0.5), (out_thread, 1.0), (err_thread, 1.0))
        raise
```

The `finally:` stays. It now clears `holder[0]` after a setup failure too, so a later stop never finds a stale `Popen`.

**Why this keeps the round 2 rules:**
- The handler is unchanged.
- This teardown runs in the dispatching thread, never in a signal handler. It uses `_terminate_process_group`, which polls with `poll()`, never `wait()`.
- A claimed worker still skips both the teardown and the joins.
- `release()` runs in the caller's `finally`, after this handler has re-raised, so it runs only after the tree is gone.

The runner's own spawn site (`lifecycle_runner.py:1344-1395`) was checked as part of the sweep. It needs no edit (see the class 1 enumeration).

#### Commit 2 — finding 2 (`scripts/agy_dispatch.py`)

**T-E1.** Add `import json` between `import importlib.util` and `import math`.

**T-E2.** Replace `_transcript_dir_mentions_cwd` (`:974-998`) with:

```python
# Bytes read past 6x the prompt size: JSON escapes one source byte to at most 6.
_TRANSCRIPT_HEAD_SLACK_BYTES: int = 65536


def _prompt_key(text: str) -> str:
    """`text` with every whitespace run collapsed to one space, as compared with a transcript."""
    return " ".join(text.split())


def _record_user_text(record: Mapping[str, Any]) -> str | None:
    """User input a transcript record holds: agy `USER_INPUT`, Claude `queue-operation` or `user`."""
    kind = record.get("type")
    if kind in ("USER_INPUT", "queue-operation"):
        content = record.get("content")
    elif kind == "user":
        message = record.get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if isinstance(content, list):
            content = "".join(
                str(block.get("text") or "")
                for block in content
                if isinstance(block, Mapping) and block.get("type") == "text"
            )
    else:
        return None
    return content if isinstance(content, str) else None


def _transcript_carries_prompt(path: str, prompt_key: str, budget: int) -> bool | None:
    """Whether the transcript at `path` opens with this dispatch's prompt; None while undecided.

    Reads at most `budget` bytes and parses whole lines only. agy and Claude record the prompt
    before the model's first record (agy `source` "MODEL", Claude `type` "assistant"), so such a
    record, or a full budget, without the prompt means another session.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(budget)
    except OSError:
        return None
    for line in head.split(b"\n")[:-1]:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        text = _record_user_text(record)
        if text is not None and prompt_key in _prompt_key(text):
            return True
        if record.get("source") == "MODEL" or record.get("type") == "assistant":
            return False
    return False if len(head) >= budget else None
```

**T-E3.** In `_transcript_roots`:
- the return annotation becomes `-> tuple[list[str], list[str]]`;
- the docstring becomes `"""Return `(claude_dirs, brain_roots)` that may hold this worker's transcripts."""`;
- the last line becomes `return claude_dirs, list(dict.fromkeys(brain_roots))`.

`needles` stays a local, used only for `encoded_names`.

**T-E4.** In `_transcript_baseline`, change `claude_dirs, brain_roots, _needles = _transcript_roots(` to `claude_dirs, brain_roots = _transcript_roots(`.

**T-E5.** Replace `_transcript_liveness_snapshot` (`:1065-1114`) with:

```python
def _transcript_liveness_snapshot(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
    spawn_wall_ns: int,
    prompt_text: str,
    baseline: Mapping[str, frozenset[str]] | None = None,
    verdicts: dict[str, bool] | None = None,
) -> int:
    """Return max post-spawn mtime_ns across this dispatch's agy brain/ and Claude project transcripts.

    A transcript is this dispatch's when its opening user input carries `prompt_text`. Entries
    named in `baseline` predate the spawn and are never stat'ed or read; `verdicts` keeps each
    decided transcript, so each one is read once.
    """
    prompt_key = _prompt_key(prompt_text)
    if not prompt_key:
        return 0
    budget = 6 * len(prompt_text.encode("utf-8")) + _TRANSCRIPT_HEAD_SLACK_BYTES
    decided = verdicts if verdicts is not None else {}

    def _is_own(path: str) -> bool:
        verdict = decided.get(path)
        if verdict is None:
            verdict = _transcript_carries_prompt(path, prompt_key, budget)
            if verdict is None:
                return False
            decided[path] = verdict
        return verdict

    claude_dirs, brain_roots = _transcript_roots(
        cwd_path, env=env, profile=profile, real_home=real_home
    )
    known = baseline or {}
    max_ns = 0
    for root in claude_dirs:
        for entry in _new_entries(root, known.get(root, frozenset())):
            if not entry.name.endswith(".jsonl"):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_mtime_ns >= spawn_wall_ns and _is_own(entry.path):
                max_ns = max(max_ns, st.st_mtime_ns)

    for root in brain_roots:
        for conv in _new_entries(root, known.get(root, frozenset())):
            try:
                if not conv.is_dir(follow_symlinks=False):
                    continue
                conv_st = conv.stat(follow_symlinks=False)
            except OSError:
                continue
            logs_dir = os.path.join(conv.path, ".system_generated", "logs")
            latest_conv_ns = conv_st.st_mtime_ns
            with contextlib.suppress(OSError):
                t_st = os.stat(os.path.join(logs_dir, "transcript.jsonl"), follow_symlinks=False)
                latest_conv_ns = max(latest_conv_ns, t_st.st_mtime_ns)
            if latest_conv_ns < spawn_wall_ns:
                continue
            # transcript.jsonl cuts a long prompt to ~4 KiB; transcript_full.jsonl keeps it whole.
            if _is_own(os.path.join(logs_dir, "transcript_full.jsonl")):
                max_ns = max(max_ns, latest_conv_ns)

    return max_ns
```

**T-E6.** In `_execute_launch`:
- add `transcript_verdicts: dict[str, bool] = {}` directly after `first_activity_seen = [False]`;
- in the probe call (`:1392-1399`), add `prompt_text=stdin_text,` after `spawn_wall_ns=spawn_wall_ns,`, and `verdicts=transcript_verdicts,` after `baseline=transcript_baseline,`.

**Probe cost (LCD-2):**
- Stat calls are unchanged.
- A transcript is read only when it is new since the spawn and has a post-spawn mtime.
- Each read is at most `6·|prompt| + 64 KiB` bytes, and happens once per transcript, because the verdict is cached.
- An undecided transcript (no complete user record yet) is re-read at the next probe, every 5 s by default.

#### Commit 3 — finding 3

##### `skills/dev-implementation/resources/scripts/manage_worker_pool.py`

**P-E1.** Add `import hashlib` between `import fcntl` and `import json`.

**P-E2.** Directly after `capture_slot_tree_sha` (which ends at `:913`), add:

```python
# Largest patch attached to a reviewer prompt; agy keeps prompts of this size whole.
REVIEW_DELTA_MAX_PATCH_BYTES = 100_000


def _review_delta_pathspecs(main_wt: Path, slot_path: Path, epic_dir: str) -> list[str]:
    """Pathspecs shared by triage-fix and review deltas: the tree minus mounts, evidence, notes, state."""
    return [
        ".",
        *(f":(exclude){rel}" for rel in _get_excluded_mounts(main_wt, slot_path)),
        f":(exclude).devtool/epic/{epic_dir}/evidence",
        f":(exclude).devtool/epic/{epic_dir}/review_audit_notes*",
        ":(exclude).devtool/state",
    ]


def review_delta(
    slot_path: Path,
    epic_dir: str,
    base: str,
    *,
    main_wt: Path | None = None,
    max_patch_bytes: int = REVIEW_DELTA_MAX_PATCH_BYTES,
) -> dict[str, Any]:
    """Return what changed in `slot_path` since `base`, as triage-fix measures it, read-only.

    `head_tree` is the slot's current tree from `capture_slot_tree_sha`. `patch` is None when the
    unified diff exceeds `max_patch_bytes`; `files` always lists every change. Raises
    `subprocess.CalledProcessError` when git cannot read `base` or the slot.
    """
    registry_root = _resolve_main_wt_for_slot(slot_path, epic_dir, main_wt)
    head_tree = capture_slot_tree_sha(slot_path, epic_dir, main_wt=registry_root)
    diff = ["git", "-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-color", "--no-renames"]
    span = [base, head_tree, "--", *_review_delta_pathspecs(registry_root, slot_path, epic_dir)]
    names = subprocess.run(
        [*diff, "--name-status", "-z", *span], cwd=slot_path, capture_output=True, check=True
    ).stdout.decode("utf-8", "replace").split("\0")
    patch = subprocess.run([*diff, *span], cwd=slot_path, capture_output=True, check=True).stdout
    return {
        "worktree": str(slot_path),
        "base": base,
        "head_sha": _git_head_sha(slot_path),
        "head_tree": head_tree,
        "files": [f"{status}\t{path}" for status, path in zip(names[0::2], names[1::2]) if status],
        "patch_bytes": len(patch),
        "patch_sha256": hashlib.sha256(patch).hexdigest(),
        "max_patch_bytes": max_patch_bytes,
        "patch": patch.decode("utf-8", "replace") if len(patch) <= max_patch_bytes else None,
    }
```

Wrap new lines longer than 88 columns by hand in the file's existing style. Do not run `ruff format` on production files: it would reformat code this plan does not touch. The same rule applies to every production edit in this plan.

**P-E3.** In `triage_fix_slot`, replace the statements `excluded_mounts = _get_excluded_mounts(registry_root, slot_path)` and `diff_pathspecs = [ … ]` (`:1950-1957`) with:

```python
    diff_pathspecs = _review_delta_pathspecs(registry_root, slot_path, epic_dir)
```

`excluded_mounts` has no other use in that function; confirm with `grep -n excluded_mounts` over its body before deleting it. The pathspec list is the same, element for element, so this is not a behaviour change.

##### `scripts/agy_dispatch.py`

**D-E1.** Directly before `def _ledgered`, add:

```python
# The line resume_context writes into an agy task-reviewer brief; run_on_pool attaches the delta below it.
_REVIEW_DELTA_LINE_RE = re.compile(
    r"^REVIEW DELTA \(epic `(?P<epic>[A-Za-z0-9._-]+)`, base "
    r"`(?P<base>[0-9a-f]{4,64}|fork:epic/[A-Za-z0-9._/-]+)`\):[^\n]*$",
    re.MULTILINE,
)
_WORKER_POOL_LOCK = threading.Lock()


def _load_worker_pool() -> ModuleType:
    with _WORKER_POOL_LOCK:
        return _load_module_by_path(
            "manage_worker_pool",
            _KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts" / "manage_worker_pool.py",
        )


def _render_review_delta(delta: Mapping[str, Any]) -> str:
    """The attached delta, bound to its base, the captured tree and HEAD, with the patch verbatim."""
    files = "\n".join(f"  {line}" for line in delta["files"])
    lines = [
        f"- `git diff {delta['base']} {delta['head_tree']}` in `{delta['worktree']}`: "
        f"`{delta['head_tree']}` is the slot tree at HEAD `{delta['head_sha']}`, captured at "
        "dispatch (task evidence, review audit notes, `.devtool/state` and cache mounts left out); "
        f"{delta['patch_bytes']} bytes, sha256 `{delta['patch_sha256']}`.",
        f"- Changed files (git name-status):\n{files}"
        if files
        else "- No file differs between the base and the current tree.",
    ]
    patch = delta["patch"]
    if patch is None:
        lines.append(
            f"- The patch is not attached: it is {delta['patch_bytes']} bytes, above the "
            f"{delta['max_patch_bytes']}-byte limit. Read each changed file above in full."
        )
    elif patch:
        longest = max((len(run) for run in re.findall(r"`+", patch)), default=0)
        fence = "`" * max(3, longest + 1)
        body = patch if patch.endswith("\n") else f"{patch}\n"
        lines.append(f"{fence}diff\n{body}{fence}")
    return "\n".join(lines)


def _attach_review_delta(prompt_text: str, cwd_path: Path) -> str:
    """Insert the delta a task-reviewer brief asks for directly below its `REVIEW DELTA` line.

    The diff is computed here, at dispatch, in `cwd_path` (the slot under review), so the
    Orchestrator that wrote the brief never reads source or test changes. A prompt without the
    line is returned unchanged.
    """
    match = _REVIEW_DELTA_LINE_RE.search(prompt_text)
    if match is None:
        return prompt_text
    try:
        base = match["base"]
        if base.startswith("fork:"):
            base = subprocess.run(
                ["git", "merge-base", "HEAD", base.removeprefix("fork:")],
                cwd=cwd_path,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        section = _render_review_delta(
            _load_worker_pool().review_delta(cwd_path, match["epic"], base)
        )
    except Exception as exc:  # git, the pool module or the slot: tell the reviewer, never guess
        section = (
            f"- No diff is attached: it could not be computed in `{cwd_path}` "
            f"({type(exc).__name__}: {str(exc)[:200]})."
        )
    return f"{prompt_text[: match.end()]}\n{section}{prompt_text[match.end() :]}"
```

**D-E2.** In `run_on_pool`, directly after `prompt_text = prompt_path.read_text(encoding="utf-8")` and `cwd_path = Path(cwd)`, add:

```python
    if mode == "read-only":
        prompt_text = _attach_review_delta(prompt_text, cwd_path)
```

The expanded text is what `_execute_launch` sends and what finding 2 compares against.

##### `scripts/resume_context.py`

**R-E1.** Directly after `_COLD_DIFF_RULE` (`:3639-3642`), add:

```python
_REVIEW_DELTA_TOKEN_RE = re.compile(r"[0-9a-f]{4,64}|fork:epic/[A-Za-z0-9._/-]+")


def _review_delta_line(epic_dir: str, base: str, fallback_files: str) -> str:
    """The line below which `agy_dispatch.run_on_pool` attaches the review delta at dispatch."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", epic_dir) or not _REVIEW_DELTA_TOKEN_RE.fullmatch(base):
        return (
            "REVIEW DELTA: none can be attached to this brief (it names no usable base "
            f"revision); read in full {fallback_files} instead."
        )
    return (
        f"REVIEW DELTA (epic `{epic_dir}`, base `{base}`): the diff from this base to the slot's "
        "current tree is attached right below this line when the brief is dispatched. If no diff "
        f"follows, none was attached; read in full {fallback_files} instead."
    )
```

**R-E2.** In the signature of `emit_handoff_prompt`, add `delta_base: str | None = None,` after `task_id: str | None = None,` (keyword-only). It is the revision an agy `task-reviewer` delta starts from; the runner passes it, and the CLI leaves it unset.

**R-E3.** In the `task-reviewer` Pass 1 agy branch (`:4061-4074`), keep `objective` as is. After it, still inside the `if`, add:

```python
            extra_block = "\n\n" + _review_delta_line(
                target_dir,
                (delta_base or "").strip() or f"fork:epic/{epic_slug}",
                "the source and test files listed under `Allowed files` in the task spec",
            )
```

**R-E4.** In the Pass 2 branch, replace the agy `objective` (`:4079-4086`) with:

```python
                objective = (
                    f"Run Pass 2 Delta-Only Verification using static read-only file inspection "
                    f"(zero shell commands — `agy --sandbox --mode plan` forbids shell execution) over "
                    f"the Fix Pass 1 delta in this brief's `REVIEW DELTA` section (`git diff {sha_ref}` "
                    f"against the slot's current tree), Pass 1 blockers, "
                    f"`{evidence_rel}`, `{bdd_rel}`, and task `## Definition of Done` `- [x]` "
                    "checkboxes as read-only Role 2.1 AI Architect & Reviewer; do NOT edit files, "
                    f"run shell commands, mark tasks done, or commit. {_COLD_DIFF_RULE}"
                )
```

**R-E5.** Replace the agy `inspect_rule` text (`:4104-4107`) with:

```python
                f"- Inspect ONLY the Fix Pass 1 delta in the `REVIEW DELTA` section below "
                f"(`git diff {sha_ref}` / `pass1_tree_sha` against the slot's current tree), "
                f"Pass 1 blockers, `{evidence_rel}`, `{bdd_rel}`, and task `## Definition of Done` "
                "`- [x]` checkboxes via read-only file tools (zero shell commands — "
                "`agy --sandbox --mode plan` forbids shell execution).\n"
```

The non-agy text stays.

**R-E6.** Directly after the Pass 2 `extra_block = ( … f"{blockers_section}" )` assignment (`:4112-4120`), add:

```python
            if is_agy_plan_ro:
                extra_block += "\n\n" + _review_delta_line(
                    target_dir,
                    (delta_base or pass1_tree_sha or "").strip(),
                    "the files and lines each Pass 1 blocker names",
                )
```

The texts still contain "PASS 2 DELTA-ONLY VERIFICATION RULES", `git diff <sha>`, `DIRECT_REGRESSION` and "strictly forbidden", all of which pre-epic tests pin. The words "pre-attached" are gone.

##### `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`

**L-E1.** Below `_REAL_SUBPROCESS_POPEN = subprocess.Popen`, add:

```python
# Start of the line resume_context writes when an agy review brief will get its delta at dispatch.
_REVIEW_DELTA_MARK = "REVIEW DELTA (epic `"
```

**L-E2.** In `_render_role_contract_brief`:
- add the keyword parameter `delta_base: str | None = None` after `task_id`;
- inside the existing signature check, replace its body with:

```python
                accepts_any = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
                if "task_id" in sig.parameters or accepts_any:
                    call_kwargs["task_id"] = task_id
                if "delta_base" in sig.parameters or accepts_any:
                    call_kwargs["delta_base"] = delta_base
```

**L-E3.** In `_build_task_reviewer_prompt`:
- add the keyword parameter `pre_task_sha: str | None = None` after `deviations`;
- pass `delta_base=(pass1_tree_sha if review_pass >= 2 else pre_task_sha) or None,` to `_render_role_contract_brief`;
- replace the `scope_inputs = ( … )` assignment and the `f"- Scope: … {scope_inputs}.\n"` line with:

```python
            if reviewer_cli != "agy":
                scope = (
                    f"`git diff {sha_ref}`, Pass 1 blockers, `run_task_checks.py status`, "
                    "and `check_bdd_traceability.py`"
                )
            elif _REVIEW_DELTA_MARK in role_header:
                scope = (
                    f"the `REVIEW DELTA` section above (`git diff {sha_ref}` against the "
                    "slot's current tree) and Pass 1 blockers"
                )
            else:
                scope = (
                    f"Pass 1 blockers, by reading the files they name (no delta is attached, "
                    f"and `git diff {sha_ref}` cannot run in agy plan mode)"
                )
```

and

```python
                f"- Scope: Delta-Only Verification — inspect ONLY {scope}.\n"
```

The non-agy line is byte-identical to today's.

**L-E4.** At the call site in `_execute_single_task` (`:3482-3491`), add `pre_task_sha=pre_task_sha,` after `deviations=deviations or None,`.

### Same-Family Enumeration

Every place checked in the epic diff (`git diff main...cd88382e`). "Fix" means it is edited above.

#### Class 1: a worker or process tree that can outlive the release of its lock, lease or slot

| Place | Result |
|---|---|
| `agy_dispatch.py:1243-1278`, the post-spawn setup in `_execute_launch` | **Defect.** Fixed (E2-E4). |
| `agy_dispatch.py:726-754`, `_WorkerSupervisor.spawn` after `factory()` | `holder[0] = proc` cannot fail. A pending stop is completed by `_finish_deferred_stop`, which ends the tree before raising. Safe. |
| `agy_dispatch.py:719-724`, `release` | Waits up to 2.0 s for a claimed teardown. `terminate_process_tree` is bounded by its own deadline (`_process_safety.py:343`, about 1.5 s). Safe, with a 0.5 s margin (RC-1). |
| `agy_dispatch.py:1680-1706` and `:2219-2276`, the direct path and host lock | The unlock happens after `_execute_launch` returns or raises. Safe after E4. |
| `agy_dispatch.py:1830-2092`, `_run_leased_attempt` | The lease is released after the restore. `_run_with_heartbeat` (`:1503`) starts its thread before any process exists. Safe after E4. |
| `agy_dispatch.py:400-426`, `_run_preflight` | A synchronous `subprocess.run`, with no lock held, and `typeset` starts no children. Safe. |
| `lifecycle_runner.py:1344-1395`, the runner's own spawn | Only `is_mock_proc` and `eff_idle` sit between the spawn and its `try`. `eff_idle` does `float()` on `RunnerConfig.idle_timeout_seconds: float \| None`, which comes from an argparse `type=float`, so it cannot raise. No edit. |
| `lifecycle_runner.py`, the batch and DAG schedulers (round 2) | They await and settle every slot before returning or re-raising. Safe. |
| `agy_dispatch.py:1455-1459`, normal exit | A descendant that left the root's process group cannot be found once the root has exited. The HLD asks for reaping on timeout, idle, disk and signal only. Unchanged on `main`; out of scope (RC-2). |
| `dev_config.py:2605-2730`, wave children | Each child holds its own lease or lock and supervises its own tree. Not in the allowed files; no defect. |
| New code: `run_on_pool` → `_attach_review_delta` | Synchronous git runs before any lease or lock. Safe. |

#### Class 2: activity, output or state of one session credited to another

| Place | Result |
|---|---|
| `agy_dispatch.py:974-998` and `:1111`, agy substring attribution | **Defect.** Fixed (T-E2, T-E5). |
| `agy_dispatch.py:1082-1092`, the Claude branch credits every new session file | **Defect.** Same fix. |
| `agy_dispatch.py:874-971`, the cwd walk | Credits any writer in the same cwd, by design (LCD-2, frozen). `.worktrees` is excluded (`:162-185`), so nested slots never count. A linked worktree's `.git` is a file, so `.git/index` is never another tree's. No edit. |
| `agy_dispatch.py:1385`, process snapshot | Only the worker's own descendants. Safe. |
| `agy_dispatch.py:1316`, the attempt log | Excluded from the cwd walk. Safe. |
| `agy_dispatch.py:525-549`, `_detect_self_kill_suspected` | The log tail can include an earlier rotated attempt (append mode). Rotation happens only when no work started, so that output is the CLI's own quota or model error. Not reachable in practice; no edit (RC-3). |
| `agy_dispatch.py:817-822`, the handler writes to `worker.log_fd` | The log is closed only after `release`, which waits for a claimed teardown. The holder is cleared before `release` on every path after E4, so the handler never writes for a released worker. Safe. |
| `lifecycle_runner.py:1026-1054`, dispatch context and result | Thread-local. Safe. |
| `lifecycle_runner.py`, `_pending_audit_notes` | Keyed by task, under `_audit_notes_lock`. Safe. |
| `manage_worker_pool.py:398-469`, journals and durable state | Keyed by sanitised epic and task, behind task_04's slug guard. Safe. |
| `LifecycleRunner.state.last_error` | Last writer wins across pool threads. Unchanged design, and slot entries carry per-slot status. No edit. |
| New code: `_attach_review_delta` | Computed only in the reviewer's own dispatch cwd. Safe. |

#### Class 3: a brief or prompt that requires something its own permissions or tools forbid

| Place | Result |
|---|---|
| `resume_context.py:4075-4111`, agy Pass 2 | **Defect.** Fixed (R-E4 to R-E6, D-E1, D-E2). |
| `lifecycle_runner.py:3108-3135`, the runner's agy Pass 2 scope | **Defect.** Fixed (L-E3). |
| `resume_context.py:4061-4074`, agy Pass 1 | **Defect** of the same class: "read the diff", with no diff and no shell. Fixed (R-E3). |
| `lifecycle_runner.py:3136-3147`, runner Pass 1 | Its header is the agy Pass 1 brief. Fixed through `pre_task_sha` (L-E3, L-E4). |
| `resume_context.py:4121-4135`, the agy fix-planner | Needs file reads only. Safe. |
| `resume_context.py:4185-4199`, the agy startup section | File reads only. Safe. |
| `resume_context.py:4163-4173`, write-mode hygiene | Shell is allowed in write mode. Safe. |
| `lifecycle_runner.py:6043-6110`, `_draft_fix_plan` | No shell needed. Safe. |
| Role 2.2's own boundary while it builds briefs | Kept by the design: `--emit-prompt brief` prints no code (the CLI test asserts it). |
| The non-agy Pass 2 brief sent to codex `--sandbox read-only` | It asks for `run_task_checks.py status`. The text is unchanged from `main` and outside the epic diff, so it was not swept (RC-4). |

### Before/After Trace

**F1.** `run_on_pool` → `_dispatch_direct_agy_locked` (holds `agy-direct-p1.lock`) → `_dispatch_direct_non_pool` → `_install_worker_sigterm_handler` registers the worker → `_execute_launch` spawns → `_start_pipe_reader(stdout)` starts → `_start_pipe_reader(stderr)` raises `RuntimeError`.
- **Before:** the exception leaves outside any `try`. `release()` discards the unclaimed worker, the flock is unlocked, and the tree and its `SIG_IGN` grandchild keep running.
- **After:** `except BaseException` runs. The worker is not claimed, so `_terminate_process_group` ends the tree (the grandchild is escalated to SIGKILL within 1 s), the started threads are joined (the stdout reader sees EOF), the exception is re-raised and `holder[0]` is cleared. Only then do `release()` and the unlock run.

**F2.** A hung worker W in `/work/repo` with prompt P. A sibling S in `/work/repo/.worktrees/sibling` starts a new agy conversation under the same `HOME` root and names `/work/repo/...`.
- **Before:** `_transcript_dir_mentions_cwd` returns True on every probe, `tr_ns` grows, `_touch_liveness_activity` runs, and W lives until `timeout_seconds`.
- **After:** S's `transcript_full.jsonl` opens without P. The verdict is cached as False, nothing is credited, and W ends with `idle_stall_timeout` after `idle_timeout`.
- **Healthy quiet agy worker Q**, prompt P, which never names its cwd:
  - before: its conversation is not credited, so Q is killed at `idle_timeout`;
  - after: the conversation opens with P, so it is credited and Q survives.

**F3.** The runner, Pass 2, with an agy reviewer.
- **Before:** the prompt says "inspect ONLY `git diff P`" and "pre-attached", and carries no delta. agy cannot run git.
- **After:** the prompt carries `REVIEW DELTA (epic E, base P)`. `_dispatch_via_pool` → `run_on_pool(mode="read-only")` → `_attach_review_delta` computes `review_delta(slot, E, P)` and inserts `git diff P T`, the HEAD, the size, the sha256, the changed files and the fenced patch. The Scope line points at that section.

The CLI path: the Orchestrator emits the brief, which holds only the marker, and runs `dev_config dispatch --cwd <slot>`, where `run_on_pool` inserts the same section.

### Convergence Options

**F1:**
- **A (selected):** move every post-spawn statement into the existing teardown `try`, and the pure setup above the spawn. One teardown covers every failure point, now and for later edits.
- **B:** wrap only the three thread starts in their own `try`. Smaller, but any statement added later between the spawn and the loop reopens the gap.
- **C:** let `release()` end any unclaimed live tree. That changes `release` for every caller, adds a second teardown path that can race the handler, and still frees nothing earlier.

**F2:**
- **A (selected):** invocation identity, the prompt carried by the first user record. Exact for both formats, immune to path aliases, and it also separates two sessions in one directory.
- **B:** keep "mentions `str(cwd)`" as an extra necessary condition on top of A. This is the literal reading of task_03 `:134`. It keeps error 2: a quiet worker whose prompt never names its cwd is still killed.
- **C:** structured cwd only. This works for Claude only. agy would then be credited for nothing (error 2 for every quiet agy worker) or by substring (the finding stays), and same-directory sessions are still credited.
- **D:** parse agy's `conversations/<id>.db` protobuf. Undocumented, and SQLite reads against a live writer.
- **E:** `claude --session-id`. That needs `persona_config.py`, which is outside the allowed files, and changes argv that pre-epic tests pin.

**F3:**
- **A (selected):** a marker in the brief and inline attachment at dispatch in `run_on_pool`. Nothing on disk, the Orchestrator never sees code, and the attachment is bound to the dispatch-time tree.
- **B:** inline attachment at brief time in `emit_handoff_prompt`. Simpler, but `--emit-prompt brief` would show the Orchestrator up to 100 KB of source and test diff. That breaks CRITICAL_RULES §8 and the `HIGH_RISK` `bounded_diff: null` rule.
- **C:** a patch file in the slot or in the git common directory. A consumer's `.gitignore` is not guaranteed, agy's sandbox may refuse reads outside the cwd, and someone must remove the file.
- **D:** drop Delta-Only for agy and run a full Pass 1-style review. That changes Pass 2's governed semantics, so it is an escalation.

### Regression tests

Every new test calls production code. Synchronisation uses `threading.Event` or polls a condition with a deadline. Each process a test starts is reaped in a `finally`. Run `ruff format` on both epic test files after pasting.

#### `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`

**New helpers.** Put them before `test_transcript_liveness_finds_the_active_claude_session_past_the_first_64_transcripts`.

```python
def _write_claude_session(path: Path, prompt: str, *, cwd: Path, mtime_ns: int) -> None:
    records = [
        {"type": "queue-operation", "operation": "enqueue", "content": prompt},
        {"type": "user", "cwd": str(cwd), "message": {"role": "user", "content": prompt}},
        {"type": "assistant", "cwd": str(cwd), "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    os.utime(path, ns=(mtime_ns, mtime_ns))


def _write_agy_conversation(conv_dir: Path, prompt: str, *, mtime_ns: int) -> Path:
    """Write an agy brain conversation in the CLI's format; return its transcript.jsonl."""
    logs = conv_dir / ".system_generated" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    records = [
        {"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": f"<USER_REQUEST>\n{prompt}\n</USER_REQUEST>"},
        {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE"},
    ]
    text = "".join(json.dumps(r) + "\n" for r in records)
    for name in ("transcript.jsonl", "transcript_full.jsonl"):
        (logs / name).write_text(text, encoding="utf-8")
        os.utime(logs / name, ns=(mtime_ns, mtime_ns))
    os.utime(conv_dir, ns=(mtime_ns, mtime_ns))
    return logs / "transcript.jsonl"
```

##### Commit 1

**N1. `test_worker_whose_pipe_thread_fails_to_start_is_reaped_before_its_registration_is_released`.**
- Parametrize `failing_start` over `1, 2, 3`, with ids `stdin_writer`, `stdout_reader` and `stderr_reader_after_stdout_started`.
- The worker is `[sys.executable, "-c", WORKER, str(gc_file)]`. `WORKER` starts `[sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)"]` with `start_new_session=True`, writes that PID to `gc_file` with `.tmp` plus `os.replace`, then sleeps for 300 s.
- Wrap `dispatch._SUPERVISOR.spawn` with `monkeypatch.setattr(dispatch._SUPERVISOR, "spawn", …)` to record the `Popen`.
- Wrap `_start_stdin_writer` and `_start_pipe_reader` with one shared call counter. On call number `failing_start`, first poll until `gc_file` exists (deadline 30 s), then raise `RuntimeError("can't start new thread")`. Otherwise call the real function and record the returned thread.
- Wrap `dispatch._SUPERVISOR.release` to record `_running_pids([root_pid, *_read_pids(gc_file)])` before calling the real one.
- Call `installed, reg = dispatch._install_worker_sigterm_handler(holder)`, then `_execute_launch(…, stdin_text="brief", timeout_seconds=60.0, idle_timeout_seconds=None)` under `pytest.raises(RuntimeError, match="can't start new thread")`, then `_restore_worker_signal_handlers(installed, reg)` in `finally`. `env` is `os.environ` without `D3NEXUS_IDLE_TIMEOUT_SECONDS` and `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB`.
- In `finally`, call `_kill_process_groups` on every recorded PID, then `proc.wait(timeout=10)` on the root.
- Assert:
  - the release record is `[{}]`;
  - `holder[0] is None`;
  - `reg not in dispatch._SUPERVISOR._workers`;
  - every recorded thread ends within `join(timeout=5)`.
- Before the fix, the root and grandchild are listed as running at release.

**N2. `test_pipe_thread_start_failure_reaps_the_worker_tree_before_the_host_lock_is_released`.**
- A copy of `test_error_in_the_supervision_loop_reaps_the_worker_before_the_host_lock_is_released` (`:2556-2627`), with these changes:
  - instead of patching `_check_free_disk_gb`, wrap `dispatch._start_pipe_reader` so that its second call (stderr, after the stdout reader started) polls until `len(_read_pids(*pid_files)) == 2`, then raises `RuntimeError("can't start new thread")`;
  - call `run_on_pool(…, min_free_disk_gb=None, timeout_seconds=60.0)` under `pytest.raises(RuntimeError, match="can't start new thread")`.
- Keep the flock recording, the same assertions (one host unlock, with `{}` running) and the same `finally`.
- Before the fix, the unlock records the running stub tree.

##### Commit 2

**N3. `test_transcript_liveness_credits_only_transcripts_that_carry_this_dispatch_prompt`.**
- Setup:
  - `ws = tmp_path/"work"/"repo"` and `env = {"HOME": str(fake_home)}`;
  - `prompt = "Review task_01 in slot one.\nReturn one JSON block.\n"`;
  - create `claude_dir` for the encoded `ws.resolve()` and `brain = fake_home/".gemini"/"antigravity-cli"/"brain"`;
  - `baseline = dispatch._transcript_baseline(...)` and `spawn_ns = time.time_ns()`.
- Write siblings, all with `mtime_ns = spawn_ns + 10**9`:
  - `_write_claude_session(claude_dir/"sibling.jsonl", "Review task_02 in slot two.", cwd=ws, …)`;
  - `_write_agy_conversation(brain/"repo-other", f"Work in {ws}-other; see {ws}.", …)`;
  - `_write_agy_conversation(brain/"nested", f"Work in {ws}/.worktrees/sibling; see {ws}.", …)`.
- `snap()` calls `_transcript_liveness_snapshot(ws, env=env, profile=None, real_home=fake_home, spawn_wall_ns=spawn_ns, prompt_text=prompt, baseline=baseline)`.
- Assert:
  - `snap() == 0`;
  - after `_write_claude_session(claude_dir/"own.jsonl", prompt, mtime_ns=spawn_ns + 2*10**9)`, `snap()` returns that value;
  - after `_write_agy_conversation(brain/"own-conv", prompt, mtime_ns=spawn_ns + 3*10**9)`, `snap()` returns that value.
- Before the fix: `TypeError` (`prompt_text`). The semantic failure is shown by N4 and N5.

**N4. `test_hung_worker_is_reaped_while_sibling_sessions_keep_writing_their_own_transcripts`.**
- Same `env` handling as `test_hung_worker_is_reaped_while_an_older_session_in_the_same_cwd_keeps_writing`.
- Wrap `dispatch._transcript_baseline` so that it sets `baseline_taken` (an `Event`) after the real call.
- A writer thread waits on `baseline_taken`. It then writes `claude_dir/"sibling.jsonl"` (prompt "Review task_02 in slot two.", `cwd=ws`) and `brain/"sibling-conv"` (text naming `{ws}/.worktrees/sibling` and `{ws}`). Until `stop` is set, it appends `{"type": "progress"}` lines to the session file and to both agy transcripts every 0.05 s (`stop.wait(0.05)`).
- Run `_execute_launch([sys.executable, "-c", "import time; time.sleep(30)"], …, stdin_text="Review task_01 in slot one.", timeout_seconds=8.0, idle_timeout_seconds=0.8, liveness_poll_interval=0.25)`.
- In `finally`, `stop.set()` and `writer.join(10)`.
- Assert `rc == 124` and that `err` starts with `idle_stall_timeout:`.
- Before the fix, the sibling activity is credited, the worker reaches the 8 s timeout, and `err` starts with `Process timeout:`.

**N5. `test_quiet_agy_worker_stays_alive_on_its_own_transcript_when_its_prompt_never_names_its_cwd`.**
- `prompt = "Review the attached delta and return one JSON block."`.
- The writer thread waits on `baseline_taken`, then runs `_write_agy_conversation(brain/"own-conv", prompt, mtime_ns=time.time_ns())`. Every 0.1 s until `stop`, it appends `{"source": "MODEL", "type": "GENERIC"}` to both transcripts.
- Run `_execute_launch([sys.executable, "-c", "import time; time.sleep(4.0)"], …, stdin_text=prompt, timeout_seconds=15.0, idle_timeout_seconds=1.5, liveness_poll_interval=0.25)`.
- Assert `rc == 0`.
- Before the fix, the conversation never names `ws`, nothing is credited, and the startup idle limit (2.0 s) kills the worker: `rc == 124`.

**Updated existing epic tests** (their names stay; `PROMPT = "Review task_01 in slot one."`):
- **`test_dspf_ec_03_transcript_liveness_and_active_stream_zero_probes`, part 1 (`:1215-1249`).**
  - Replace the `sess.jsonl` write with `_write_claude_session(claude_dir / "sess.jsonl", PROMPT, cwd=ws, mtime_ns=spawn_ns + 10**9)`.
  - Replace the `transcript.jsonl` write with `_write_agy_conversation(brain_conv, PROMPT, mtime_ns=spawn_ns_2 + 10**9)`.
  - Pass `prompt_text=PROMPT` to both snapshot calls.
  - Drop the three `time.sleep(0.02)` calls, since the mtimes are now explicit.
- **`test_transcript_liveness_finds_the_active_claude_session_past_the_first_64_transcripts`.** Replace the `os.utime` of `in_dir_order[-1]` with `_write_claude_session(session_dir / in_dir_order[-1], PROMPT, cwd=ws, mtime_ns=active_ns)`, and pass `prompt_text=PROMPT`.
- **`test_transcript_liveness_finds_the_active_agy_conversation_past_the_first_32_conversations`.** Replace the `os.utime(active, …)` with `_write_agy_conversation(brain / in_dir_order[-1], PROMPT, mtime_ns=active_ns)`, and pass `prompt_text=PROMPT`.
- **`test_transcript_liveness_ignores_sessions_that_existed_before_the_worker_started`.**
  - Replace `recording_mentions` and its monkeypatch with a wrapper around `dispatch._transcript_carries_prompt(path, prompt_key, budget)` that appends `path` to `inspected`.
  - `snapshot()` passes `prompt_text=PROMPT` and one shared `verdicts={}` dict, created before the first call.
  - Write `worker.jsonl` with `_write_claude_session(…, PROMPT, …, mtime_ns=worker_ns)`, and `worker-conv` with `_write_agy_conversation(…, PROMPT, mtime_ns=agy_ns)`.
  - Final assertion: `inspected == [str(worker), str(brain / "worker-conv" / ".system_generated" / "logs" / "transcript_full.jsonl")]`. Each transcript is read once, and the pre-existing ones never.
  - `cwd_line` is now unused; delete it.

#### `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` (commit 3)

Add `import hashlib`. Every test name contains `review_delta`.

**New helpers.** Put them after `_seed_runner_epic`.

```python
def _add_slot(repo: Path, epic: str, n: int = 1) -> Path:
    slot = repo / ".worktrees" / f"{epic}-slot-{n}"
    _git(repo, "worktree", "add", "-q", "-b", f"epic/{epic}-slot-{n}", str(slot), f"epic/{epic}")
    return slot


def _raw_diff(cwd: Path, base: str, head: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-color", "--no-renames", base, head],
        cwd=cwd, capture_output=True, text=True, check=True,
    ).stdout
```

**N6. `test_runner_review_briefs_for_an_agy_reviewer_carry_a_review_delta_line`.**
- `_seed_runner_epic` and `_new_runner`. The kit default reviewer is agy under the autouse fake home.
- Pass 2: `runner._build_task_reviewer_prompt("task_01_a", None, epic_wt, head, review_pass=2, pass1_tree_sha="0123abcd" * 5, pass1_blockers=[{"id": "B-1", "file": "src/task_01_a.py", "summary": "s"}])`. It contains:
  - `` f"REVIEW DELTA (epic `{epic}`, base `{'0123abcd' * 5}`)" ``;
  - a `- Scope:` line with "`REVIEW DELTA` section above" and `git diff 0123abcd…`;
  - no "pre-attached".
- Pass 1 with `pre_task_sha=head` contains `` f"base `{head}`" ``.
- `git status --porcelain` of `epic_wt` is unchanged by both calls.
- Before the fix there is no marker.

**N7. `test_runner_dispatches_each_agy_review_pass_with_its_review_delta`.**
- Setup:
  - seed with `["task_01_a"]`, then set `review_tier: "full"` in `epic_wt/.devtool/features/task_01_a.md` and commit it in `epic_wt`;
  - write `<fake_home>/.d3nexus/agy_profiles.json` = `{"schema_version": 1, "pool": []}`;
  - `runner = _new_runner(epic_wt, epic)`;
  - `runner.dispatcher.pool_dispatcher = lambda binding, mode, **kw: agy_dispatch.run_on_pool(binding, mode, launcher=launch, host_profile="p1", **kw)`.
- `launch(argv, *, cwd, env, stdin_text, profile, via_ag_run)`:
  - if `"--sandbox" in argv`, record `stdin_text` and return a fenced JSON verdict, with `head_sha` set to `git rev-parse HEAD` in `cwd`: Pass 1 is `CHANGES_REQUESTED` with blocker `B-1`, and Pass 2 is `APPROVED`, both with `done_gate` `PASS`;
  - otherwise write `src/task_01_a.py` = `BASE = 1\n` on the first call and `BASE = 2\n` on the second, `git commit -qam`, and return the implementer summary JSON (`status` DONE, `verify` PASS, `head_sha`, `changed_files`, `review_tier` full), as in `tests/test_trc_runner_and_acceptance.py:270-300`.
- Assert:
  - `runner._execute_single_task("task_01_a")` returns True;
  - the first reviewer stdin holds the marker, `-BASE = 0` and `+BASE = 1`;
  - the second holds the marker, `-BASE = 1` and `+BASE = 2`, and not `-BASE = 0`.
- Before the fix, neither holds a diff.

**N8. `test_emitted_agy_review_brief_gets_its_review_delta_only_when_dispatched`**, parametrized over `review_pass` 1 and 2.
- Setup:
  - seed, `slot = _add_slot(repo, epic)`;
  - commit `BASE = 1` in the slot;
  - `p1 = manage_worker_pool.capture_slot_tree_sha(slot, epic)`;
  - for pass 2, also commit `BASE = 2`.
- Emit the brief with `_run_resume_cli(epic_wt, ["--emit-prompt", "brief", "--brief-role", "task-reviewer", "--epic", epic, "--task", "task_01_a", "--review-pass", str(n), *(["--pass1-tree-sha", p1] if n == 2 else [])], home_dir=fake_home)`.
- Assert on the brief: return code 0, no `BASE = ` in stdout (the Orchestrator sees no code), and the marker present (base `p1` for pass 2, `fork:epic/<epic>` for pass 1).
- Write stdout to a prompt file. Run `agy_dispatch.run_on_pool(persona_config.resolve_persona("ai_architect_reviewer", slot, real_home=fake_home), "read-only", prompt_file=…, cwd=slot, log=…, owner={"repo": slot.name, "epic": epic, "task": "task_01_a", "slot": 1, "role": "task-reviewer", "pid": os.getpid(), "host": "test"}, real_home=fake_home, host_profile="p1", launcher=capture)`, where `capture` records `stdin_text` and returns `(0, "```json\n{}\n```\n", "")`.
- Assert on the dispatch:
  - `res.status == "ok"`;
  - with `head_tree = capture_slot_tree_sha(slot, epic)` and `base = p1` (pass 2) or `git merge-base HEAD epic/<epic>` (pass 1), the stdin contains `` f"`git diff {base} {head_tree}`" ``, contains `_raw_diff(slot, base, head_tree)` verbatim, and contains its sha256;
  - `git status --porcelain` is empty in both `slot` and `epic_wt`.
- Before the fix there is no marker and no diff.

**N9. `test_review_delta_above_the_size_limit_lists_every_file_and_attaches_no_patch`.**
- In a slot, commit `src/big.py` with `"".join(f"LINE_{i:06d} = {i}\n" for i in range(8000))`, which is over 100 KB.
- Call `agy_dispatch._attach_review_delta(f"REVIEW DELTA (epic `{epic}`, base `{base}`): x\n", slot)`, with `base` the commit before.
- Assert:
  - `A\tsrc/big.py` is listed;
  - the text says "The patch is not attached";
  - there is no "```diff" and no `+LINE_000001`.
- Before the fix: `AttributeError`.

**N10. `test_review_delta_fence_outlasts_backticks_in_the_patch`.**
- Commit `docs/x.md` containing "```python\nx = 1\n```\n".
- The attached section contains "````diff\n" and ends that block with "````".
- Before the fix: `AttributeError`.

**N11. `test_review_delta_that_cannot_be_computed_is_reported_and_needs_no_shell`.**
- `_run_resume_cli(…, "--review-pass", "2")` without a SHA prints "REVIEW DELTA: none can be attached" and no "pre-attached".
- `_attach_review_delta(marker with base "feedface", slot)` contains "No diff is attached: it could not be computed".
- Before the fix: "pre-attached" is present.

**N12. `test_write_mode_dispatch_never_attaches_a_review_delta`.**
- Call `run_on_pool(<programmer binding>, "write", prompt_file=<file holding a valid marker line>, cwd=slot, launcher=capture, …)`.
- The captured stdin equals the file text.
- This is a pin, not a regression: it already passes before the fix.

### Existing tests that pin the touched behaviour (none edited unless listed above)

- **F1:**
  - every test in `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`;
  - `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_v142_task_contract_and_dispatch.py` (it wraps `agy_dispatch.subprocess.Popen`);
  - `tests/test_pwd_dispatch_wave.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_phase3_watchdog_se12_and_c7.py`.
- **F2:** the four updated transcript tests, and `test_hung_worker_is_reaped_while_an_older_session_in_the_same_cwd_keeps_writing` (`stdin_text=""` attributes nothing, so it still expects an idle stall).
- **F3, briefs:**
  - `tests/test_trc_reviewer_briefs_and_governance.py`: pins "PASS 2 DELTA-ONLY VERIFICATION RULES", `git diff <sha>`, `DIRECT_REGRESSION` and "strictly forbidden";
  - `tests/test_trc_runner_and_acceptance.py:387`: pins `git diff [0-9a-f]{40}\b`;
  - `tests/test_vint_reports_and_briefs_integration.py:602-624`: pins `_COLD_DIFF_RULE`;
  - `tests/test_assistant_orchestrator_handoff.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_lte_headless_flags.py`, `tests/test_fpg_runner_personas.py`;
  - the epic's own `test_task_reviewer_pass2_scope_omits_shell_checks_for_agy_reviewer` and `test_dspf_hp_05_…`.
- **F3, pool:** `tests/test_trc_worker_pool_triage.py` (the `triage_fix_slot` pathspecs), `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_phase1b_pool_and_envelopes.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_v142_pool_and_rust_cache.py`.

### Scoped commands

Every command is shorter than 5 minutes; if one reaches the limit, split it by file.
- Only the `dspf_ar_05` runner test runs the live `scripts/verify.sh`, `--static-only`, and it sets `VERIFY_SH_ACTIVE=1` itself. It is excluded from the runner bulk run and run alone.
- `tests/test_token_throttling_acceptance.py` needs `VERIFY_SH_ACTIVE=1`.
- No other listed file runs `verify.sh`.

**Run alone,** one at a time, with nothing heavy beside them (no `-n`, no `verify.sh`). They start process trees with deadlines of a few seconds.

```bash
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_dispatch_supervision_and_telemetry_integration.py -k "pipe_thread or hung_worker or own_transcript or transcript_liveness or dspf_ec_03"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_dispatch_supervision_and_telemetry_integration.py -k "pool_thread_dispatched or ctrl_c_on_a_main_thread or attempt_log_lock_held_by_another or between_fork_and_registration or error_in_the_supervision_loop or supervisor_installs_nest"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_dispatch_supervision_and_telemetry_integration.py -k "not (pipe_thread or hung_worker or own_transcript or transcript_liveness or dspf_ec_03 or pool_thread_dispatched or ctrl_c_on_a_main_thread or attempt_log_lock_held_by_another or between_fork_and_registration or error_in_the_supervision_loop or supervisor_installs_nest)"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "spawn_refused_after_a_stop or worker_raises or ctrl_c or timeout_keeps or killed_mid_task or two_live_workers"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "dspf_ar_05"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_lifecycle_runner.py
```

**May run two at a time,** beside each other or beside lint, never beside the commands above.

```bash
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "not (spawn_refused_after_a_stop or worker_raises or ctrl_c or timeout_keeps or killed_mid_task or two_live_workers or dspf_ar_05)"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_fpg_agy_dispatch.py tests/test_fpg_dispatch_and_quota.py tests/test_v142_task_contract_and_dispatch.py tests/test_pwd_dispatch_wave.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_trc_reviewer_briefs_and_governance.py tests/test_vint_reports_and_briefs_integration.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_phase2b_cli_and_stage4.py tests/test_lte_headless_flags.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_trc_runner_and_acceptance.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_fpg_runner_personas.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_pool_slug_and_observations_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_trc_worker_pool_triage.py tests/test_plq_worker_pool_polyglot.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_v142_pool_and_rust_cache.py tests/test_phase1b_pool_and_envelopes.py
VERIFY_SH_ACTIVE=1 timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_token_throttling_acceptance.py
ruff check scripts/agy_dispatch.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py
ruff format --check tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py
mypy scripts/agy_dispatch.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py --ignore-missing-imports --follow-imports=silent
```

**RED runs:**
- commit 1: the first "Run alone" command with `-k pipe_thread`, 4 failures;
- commit 2, on top of commit 1: the first "Run alone" command with `-k "transcript_liveness or hung_worker_is_reaped_while_sibling or own_transcript or dspf_ec_03_transcript"`, 7 failures (N3, N4, N5, and the four updated tests: `TypeError` on `prompt_text`, or `AttributeError` on `_transcript_carries_prompt`);
- commit 3: the runner command with `-k review_delta`, 7 failures (N6 to N11; N8 counts twice; N12 passes).

**GREEN runs:** after each commit, every command whose files that commit touches; after commit 3, every command.

### Commits

Three commits. Each stands alone: commit 2 needs no commit 3 code, and commit 3 touches no transcript code.

```text
[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Reap the worker when its pipe threads cannot start

- Run every statement after the spawn inside the teardown try
- Join only the I/O threads that started
```

```text
[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Credit only transcripts that carry the dispatch prompt

- Attribute agy and Claude transcripts by their opening user input
- Read agy transcript_full.jsonl, where the prompt is kept whole
- Read each new transcript once per dispatch
```

```text
[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Attach the review delta to agy reviewer prompts at dispatch

- Mark agy task-reviewer briefs with the delta base for both passes
- Attach the slot delta in run_on_pool for read-only dispatches
- Share the triage-fix pathspecs with the review delta
- Point the runner's Pass 2 scope at the attached section
```

### Residual risks

- **RC-1.** `release()` waits 2.0 s for a claimed teardown. `terminate_process_tree` ends at about 1.5 s, so the margin is 0.5 s on a stalled host. This comes from round 2 and is unchanged.
- **RC-2.** Descendants that left the root's process group are not reaped after a normal exit. Unchanged on `main`; the HLD does not require it.
- **RC-3.** `_detect_self_kill_suspected` can read an earlier rotated attempt from the same log. Not reachable in practice.
- **RC-4.** The non-agy Pass 2 brief asks codex `--sandbox read-only` to run `run_task_checks.py status`. Unchanged on `main`; outside the epic diff.
- **RC-5.** agy work recorded in another conversation is not credited, for example a subagent conversation, if agy writes one as a separate brain directory. I saw no such conversation (2,920 of 2,933 open with the user request), but I cannot rule it out. The process and cwd signals still apply.
- **RC-6.** If a future agy version stops writing `transcript_full.jsonl`, or truncates prompts in it, its workers lose transcript credit (error 2) rather than gaining false credit. The probe then falls back to pipes, CPU and the cwd walk.
- **RC-7.** A reviewer dispatched with a `--cwd` that is not the slot gets a truthful delta of that cwd. The section names the worktree it was computed in.
- **RC-8.** The F2 parenthetical in task_03 `:134` (see the frozen-decision note under finding 2). Option F2-B is the fallback if Role 1.0 rules it frozen.

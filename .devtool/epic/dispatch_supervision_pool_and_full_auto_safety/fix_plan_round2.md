# Fix plan: cross-model review round 2

Two read-only planners wrote Part A (finding 1) and Part B (findings 2 and 3). A third one reconciled them in Part C. Part C overrides Parts A and B wherever they differ.

## Part C: reconciliation (takes precedence)

## Part C: one change from the round 2 plans A and B (overrides A and B)

Status: PLANNED. Code at `f125cd1e`, base `main`. Halt criteria: none.

Wherever Part C names an edit, its text replaces the text in A or B. An edit Part C does not name stays as A or B wrote it.

### C1. Verdicts on the five conflicts

**1. Two registries. Keep A's `_SUPERVISOR` and drop B's `_DispatchSupervisor`.**
- A's registry already covers every worker this process starts:
  - the agy paths, through `_install_worker_sigterm_handler`;
  - the runner's claude, codex and kiro paths, through `spawn_supervised`.
- B's registry adds three things, and none is needed:
  - A reap from the scheduler thread. On a signal, A's handler has already ended every tree before the exception reaches the scheduler. On an exception that does not come from a signal, the scheduler awaits the workers (conflict 2).
  - A refusal flag. A's `stop_signum` already refuses new spawns.
  - A cancel note. A refused spawn now carries its own note (conflict 4).
- B's registry has two defects of its own:
  - It never sees the pooled agy trees, because it relies on X3.
  - X1 lets the handler call `stop()`. `stop()` calls `_terminate_pgid_safely`, and that calls `proc.wait(timeout=0.5)`. On Python 3.15, `wait(timeout)` takes `_waitpid_lock` with a blocking `with` (`subprocess.py:2316`). An interrupted main-thread `communicate()` holds that lock, so the handler deadlocks. This is the same deadlock class as `5df55584`.

**2. `terminate_active_workers()`: not provided. Drop both of B's `self._dispatch_supervisor.stop(...)` calls (R13 and D8).**
- A signal stop is already complete when KeyboardInterrupt reaches a scheduler.
- An exception that does not come from a signal (a bug in the scheduler, or a thread that fails to start) awaits the running workers until their own limits end them, then settles them. This is what `with ThreadPoolExecutor` did before, but now every slot gets recorded.
- A stop API that other threads could call would need its own lifetime rules, and that would reopen conflict 5.

**3. Shutdown. SIGTERM and SIGHUP use A's re-send; SIGINT uses B's settle-and-re-raise.**

Why the threaded runner re-sends SIGTERM and SIGHUP instead of raising:
1. **The shutdown stays bounded.** Settling would wait for worker threads that may sit inside a `subprocess.run` nobody supervises (checks, git, with no timeout). Python also joins the non-daemon executor threads at exit.
2. **An exception would kill a git command halfway.** A `SystemExit` raised at an arbitrary point on the main thread lands inside that thread's `subprocess.run(git merge …)`, and `run()` SIGKILLs its child on any exception. With the re-send, a git child (which `kill <pid>` does not reach) finishes its work.
3. **After SIGHUP the terminal is gone**, so settlement would print to a dead tty.
4. **The work is safe without settlement.** B's `runner_pid` stamp makes a resume judge the slot by its git state.

Ctrl-C is the interactive "stop and tidy up" signal, so it raises KeyboardInterrupt, and the schedulers await, settle and re-raise.

| Signal | Situation | Result | Bound | Exit |
|---|---|---|---|---|
| SIGTERM / SIGHUP | runner whose workers run on pool threads, or its own claude/codex/kiro dispatch on the main thread | the handler ends every registered tree, then restores `SIG_DFL` and re-sends; the process dies; slots stay `working` with `runner_pid` | at most 1.5 s × live trees + 2 s per pool-thread spawn in flight (2 slots: 3 s, worst case 7 s), then death | -15 / -1 (shell 143 / 129) |
| SIGTERM / SIGHUP | agy dispatch on the main thread (`dev_config dispatch`, a wave child, the runner's one-task agy batch) | `SystemExit(128+n)`; lease and host lock are freed after the tree is gone; the runner marks that one slot `failed` | handler ≤ 1.5 s, plus unwind, plus one slot's git writes | 143 / 129 |
| SIGINT | at least one worker registered | the handler ends every tree, then raises KeyboardInterrupt; dispatches return at once, later spawns are refused, every slot is settled, then the exception is re-raised | handler bound + reader joins (≤ 2 s) + settlement git; open cases in RC-1 | -2 (shell 130) |
| any | no worker registered | the previous disposition, unchanged; no stop state | — | as today |

A second signal after teardown behaves as follows:
- SIGTERM or SIGHUP: the process dies at once.
- SIGINT: a fresh KeyboardInterrupt abandons settlement. The stamp still protects the slots.

**4. `ModelDispatcher.dispatch`: keep it one function, with no `_supervise_direct` split.**
- B split `dispatch` only to wrap its register and unregister calls, which are gone with conflict 1. Every edit now applies in place (C-R3 and C-R5).
- A's refused spawn is a defect:
  - it raises `OSError`, which takes the runner's `Failed to spawn process: …` branch (`lifecycle_runner.py:1315-1316`) and `_execute_launch`'s branch (`agy_dispatch.py:963-964`);
  - that text matches `persona_config.py:163` (`r"Failed to spawn process"`, pinned by `tests/test_fpg_dispatch_and_quota.py:349`), so it is classified `model_unavailable`;
  - the runner then halts with `MODEL_UNAVAILABLE` (`lifecycle_runner.py:2136-2185`).
- Replacement:
  - `spawn()` raises a new `WorkerSpawnRefused(RuntimeError)`;
  - both spawn sites catch it first and return `130, "", "dispatch cancelled: stopping on SIGINT"` (or SIGTERM, SIGHUP);
  - the exit code is not 127 and the text matches no model pattern, so the result is `task_failure`.

**5. Stop-state lifetime: module-level, set only by the handler, cleared at the outermost `uninstall()`.**
- **A second run in the same process.** Each `main()` call opens and closes its own scope, so its stop is cleared on exit.
- **The epic queue.** It runs inside one `main()` scope:
  - SIGTERM and SIGHUP end the process;
  - KeyboardInterrupt is re-raised by `run()` (`:2408-2411`) and by `run_full_auto_queue` (`:8755-8779`), so it leaves the scope and the stop is cleared.
- **The one place that swallows Ctrl-C** is the Principal Review `input()` (`:4130-4139`). It runs while no worker is registered, so the handler passes the signal on and sets no stop. That holds only with the prune fix in C2/A-2.
- **Tests that call the runner without `main()`** install no handler, so no stop is ever set. Tests that open a scope restore it on exit.
- **B's per-runner `stop_reason`** was never reset, so a second `run()` on the same runner would have refused every dispatch. It is dropped.

### C2. Other defects in A and B

**A-1, race: a deferred stop can be lost.**
- The handler defers when the main thread is `spawning` (A `_on_signal`). A finishes that stop only in the late-spawn branch.
- If the signal lands after `worker.spawning = True` but before the `stop_signum` check, A's refusal branch raises without finishing the stop. The same happens if `factory()` raises after the deferral.
- Effect: pool-thread trees are never ended, and `teardown_done` stays False. Every later signal then hits `return` in `_on_signal`, so the process never exits by signal.
- Fix: `spawn()` calls `_finish_deferred_stop()` in its `finally` (C-E3c).

**A-2, leak: auto registrations are never pruned.**
- `_prune_reaped` drops an auto worker only when it has a proc with a `returncode`. Two cases leave holder None and stay registered for good:
  - a failed spawn (for example `FileNotFoundError`);
  - every direct `_execute_launch` call, whose `finally` clears `active_proc_holder[0]` (`agy_dispatch.py:1202`).
- In a runner, a later Ctrl-C at `:4133` then sees a non-empty registry, sets a stop for the rest of `main()`, and every later dispatch is refused.
- Fix: prune auto workers that are not spawning and have no proc or a reaped proc. Auto workers are created with `spawning=True`, so pruning cannot race their spawn (C-E3b, C-E3d).

**A-3: R2 is not needed.** Every new `_terminate_pgid_safely` call sits inside `contextlib.suppress(Exception)` (C-R5). Drop R2. A's R3 part 2 (reaping in the `except Exception` blocks) is replaced by C-R5.

**A-4, wrong line reference:** the mock `poll` side effect is at `tests/test_lifecycle_runner.py:362-365`, not `:351-354`.

**A-5: A's test 2 is replaced** by C-T2, which covers two pool-thread trees, the slots and the resume. The claude pool-thread communicate path stays covered by A's test 6.

**B-1:** the deadlock in X1 and the `stop_reason` that is never reset (see C1, conflicts 1 and 5).

**B-2: R10 is not needed.** For a stamped dirty `working` slot, `init_slots` raises `PoolError(code="SLOT_PRESERVED_FAILED")`, a `RuntimeError`. The runner already catches that at `lifecycle_runner.py:4773-4779` and records it in `last_error`. Drop R10.

**B-3: R15 and its test are not needed** by any finding. The sequential path has no slot to wipe. Drop both.

**B-4: B's scheduler Ctrl-C test injects KeyboardInterrupt from a patched `wait_futures` without any signal.** With one registry and no `stop()`, nothing reaps the workers, so the 15 s bound fails. Replaced by C-T3, which sends a real SIGINT inside `supervise_worker_signals()`.

**B-5: the two `streaming` cases of `test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log` pass before the fix.** They are pins, not regressions, and streaming errors are covered by the main-thread Ctrl-C test. Drop that parameter.

**B-6, lint:** once `stop()` is gone, D8's `except BaseException as exc:` leaves `exc` unused (ruff F841). Write `except BaseException:` (C-R14).

**B-7: the `SLOT_NOT_A_WORKTREE` refusal is not needed** by the three findings (it is round 1 residual 5). Drop the refusal and its test. Keep `_is_own_worktree`, because P2 needs it to avoid judging a directory by the enclosing checkout's git state.

**B-8, line reference:** `save_state` ends at `:2265`, not `:2264`.

**Existing tests that would break:** none found against Part C. Callers checked:
- the mock-`Popen` tests: `test_lifecycle_runner.py:289-376`, `test_lfwh…:495-525`, `test_fpg_runner_personas.py:1320/1464/1589`, `test_v142_task_contract_and_dispatch.py:710-730` (`wraps=`);
- the `_install_worker_sigterm_handler` callers: `test_dspf_dispatch…:1187-1200, 1656-1700`;
- the pinned `Failed to spawn process` classification.

### C3. What happens to each edit of A and B

#### `scripts/agy_dispatch.py`

**Unchanged from A:** E1, E2, E4b, E4c, E5.

**E3: keep, with these replacements.**

*C-E3a.* Insert directly after `_SUPERVISOR_POLL_SECONDS: float = 0.02`:

```python
class WorkerSpawnRefused(RuntimeError):
    """A worker was not started, or was ended as it started, because this process is stopping."""


def _stop_note(signum: int | None) -> str:
    name = signal.Signals(signum).name if signum is not None else "a signal"
    return f"dispatch cancelled: stopping on {name}"
```

*C-E3b.* In `_WorkerSupervisor.register`, inside the `_SupervisedWorker(...)` call, add a line after `auto=auto,`:

```python
            spawning=auto,  # an auto registration comes from spawn(), which is about to fork
```

*C-E3c.* Replace A's `spawn` and delete `_stop_late_spawn`. Put `_finish_deferred_stop` directly after `spawn`:

```python
    def spawn(
        self,
        factory: Callable[[], subprocess.Popen[str]],
        holder: list[subprocess.Popen[str] | None],
    ) -> tuple[subprocess.Popen[str], _SupervisedWorker]:
        """Start `factory()` as `holder`'s registered worker; raise WorkerSpawnRefused once a stop arrived."""
        self._prune_reaped()
        worker = next((w for w in tuple(self._workers) if w.holder is holder), None)
        if worker is None:
            worker = self.register(holder, auto=True)
        proc: subprocess.Popen[str] | None = None
        # Set before the stop check: the handler then sees this spawn, or the spawn sees the stop.
        worker.spawning = True
        try:
            if self.stop_signum is None:
                proc = factory()
                holder[0] = proc
        finally:
            worker.spawning = False
            self._finish_deferred_stop()
        signum = self.stop_signum
        if proc is not None and signum is None:
            return proc, worker
        if proc is not None:
            # The stop landed while proc was starting, so the handler may have passed it by.
            _terminate_process_group(
                proc, log_stream=worker.log_stream, warnings_sink=worker.warnings_sink
            )
        raise WorkerSpawnRefused(_stop_note(signum))

    def _finish_deferred_stop(self) -> None:
        """Complete a stop the handler left to this main-thread spawn (see `_on_signal`)."""
        signum = self.stop_signum
        if (
            signum is not None
            and not self.teardown_done
            and threading.current_thread() is threading.main_thread()
        ):
            self._complete_stop(signum, None)
```

*C-E3d.* Replace A's `_prune_reaped`:

```python
    def _prune_reaped(self) -> None:
        """Drop auto registrations whose spawn failed, ended, or has been waited for."""
        for worker in tuple(self._workers):
            if not worker.auto or worker.spawning:
                continue
            proc = worker.holder[0]
            if proc is None or proc.returncode is not None:
                self._workers.discard(worker)
```

*C-E3e.* In `spawn_supervised`, change the docstring to `"""Start a worker through `factory` as a supervised tree; raises WorkerSpawnRefused after a stop signal."""`.

**E4a: replace.** The statement replaces the `subprocess.Popen(...)` statement inside the existing `try:` (`:946-957`). Add the new `except` above the two that stay:

```python
    try:
        proc, supervised = _SUPERVISOR.spawn(
            lambda: subprocess.Popen(
                argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.PIPE if use_stdin_pipe else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,
            ),
            active_proc_holder,
        )
    except WorkerSpawnRefused as exc:
        # The process is stopping on a signal: a cancelled task, never an unavailable model.
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{exc}\n")
        return 130, "", str(exc)
    except FileNotFoundError:
```

The rest of `except FileNotFoundError:` and `except OSError as exc:` stays unchanged.

#### `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`

| Edit | Disposition |
|---|---|
| A-R1 (`main()` scope) | keep |
| A-R2 | drop |
| A-R3 | replace with C-R3 |
| B-R1 (`TEARDOWN_DRAIN_SECONDS`) | keep |
| B-R2 (`_exception_detail`, `_decode_stream`, `_append_line`) | keep |
| B-R3 (`supervisor` argument) | drop |
| B-R4 | replace with C-R4 (`_drain_after_teardown` only; `_with_cancel_note` dropped) |
| B-R5 | replace with C-R5 |
| B-R6 | keep `_SlotOutcome` only; drop `_DispatchSupervisor` |
| B-R7 | keep only `self._state_file_lock = threading.Lock()` after `self._checkpoint_lock = threading.Lock()`; drop the supervisor lines |
| B-R8 (locked `save_state`) | keep |
| B-R9 (`detail=`) | keep |
| B-R10, B-R11 | drop |
| B-R12 (`_sync_slot_for_task`, `_run_task_in_slot`, `_settle_slot_outcome`) | keep |
| B-R13 | keep, with C-R13 |
| B-R14 | keep D1-D7; replace D8 with C-R14 |
| B-R15 | drop |

**C-R3.** In `dispatch`, replace the spawn `try:` and its first two lines, from `try:` (`:1293`) through `)` (`:1303`), with the block below. Insert the `except agy.WorkerSpawnRefused` branch above `except FileNotFoundError:`. Both existing branches stay as they are.

```python
        agy = _agy_dispatch()
        try:
            proc = agy.spawn_supervised(
                lambda: subprocess.Popen(
                    cmd,
                    cwd=self.worktree_dir,
                    env=launch_env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    start_new_session=True,
                )
            )
        except agy.WorkerSpawnRefused as exc:
            # This process is stopping on a signal: a cancelled task, not an unavailable model.
            err_msg = str(exc)
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=130,
                stdout="",
                stderr=err_msg,
            )
            return 130, "", err_msg
        except FileNotFoundError:
```

**C-R4.** Put this directly after `_terminate_pgid_safely`:

```python
    @staticmethod
    def _drain_after_teardown(
        proc: subprocess.Popen[str],
        first_timeout: subprocess.TimeoutExpired | None,
    ) -> tuple[str, str]:
        """Return what the torn-down tree wrote to both pipes, waiting at most `TEARDOWN_DRAIN_SECONDS`.

        `communicate()` keeps what it already read, so this returns everything from the start. A
        descendant that escaped the reaper can hold the pipes open; the second timeout then yields
        the output read so far, and the pipes are closed.
        """
        try:
            out, err = proc.communicate(timeout=TEARDOWN_DRAIN_SECONDS)
        except subprocess.TimeoutExpired as exc:
            out, err = exc.output, exc.stderr
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    with contextlib.suppress(OSError, ValueError):
                        pipe.close()
        except Exception:
            out, err = (
                (first_timeout.output, first_timeout.stderr)
                if first_timeout is not None
                else (None, None)
            )
        return _decode_stream(out), _decode_stream(err)
```

**C-R5.** Five in-place edits in `dispatch`. Nothing moves to a new method.

(a) Communicate path. Replace from `except subprocess.TimeoutExpired:` (`:1348`) through the first `return 1, "", err_msg` (`:1370`) with:

```python
            except subprocess.TimeoutExpired as exc:
                self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, exc)
                err = _append_line(
                    err,
                    f"Process timeout: execution timed out after {self.timeout_seconds}s",
                )
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=124,
                    stdout=out,
                    stderr=err,
                )
                return 124, out, err
            except BaseException as exc:
                # An error, Ctrl-C or SystemExit while waiting: end the tree and keep what it wrote.
                with contextlib.suppress(Exception):
                    self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, None)
                err = _append_line(
                    err, f"Process execution error: {_exception_detail(exc)}"
                )
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=1,
                    stdout=out,
                    stderr=err,
                )
                if not isinstance(exc, Exception):
                    raise
                return 1, out, err
```

(b) Directly above the streaming `try:` (`:1372`), insert:

```python
        out_chunks: list[str] = []
        err_chunks: list[str] = []
        readers: list[threading.Thread] = []
```

(c) Delete the two declarations inside that `try` (`:1380-1381`).

(d) Replace `t_out.start()` and `t_err.start()` (`:1402-1403`) with:

```python
            t_out.start()
            readers.append(t_out)
            t_err.start()
            readers.append(t_err)
```

(e) Replace the final `except Exception as exc:` block (`:1453-1463`) with:

```python
        except BaseException as exc:
            # An error, Ctrl-C or SystemExit while waiting: end the tree and keep what it wrote.
            with contextlib.suppress(Exception):
                self._terminate_pgid_safely(proc)
            for reader in readers:
                reader.join(timeout=1.0)
            partial_out = "".join(out_chunks)
            partial_err = _append_line(
                "".join(err_chunks),
                f"Process execution error: {_exception_detail(exc)}",
            )
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout=partial_out,
                stderr=partial_err,
            )
            if not isinstance(exc, Exception):
                raise
            return 1, partial_out, partial_err
```

These stay byte-identical: the successful communicate branch, the stdin block, `_drain`, the poll loop, the timeout and idle block, and the streaming success path.

**C-R13.** In B's `_run_pool_batch`, the block around the first `wait_futures(futures)` becomes:

```python
                try:
                    wait_futures(futures)
                except BaseException as exc:
                    # Ctrl-C or SystemExit while waiting: await every worker so each slot is
                    # recorded. Under main() the stop signal has already ended their trees.
                    interrupt = exc
                    wait_futures(futures)
```

**C-R14.** Replace B's D8 with:

```python
        except BaseException:
            # Ctrl-C, SystemExit or an error on this thread: record every in-flight worker before
            # the exception leaves. Under main() a stop signal has already ended their trees.
            for slot_idx in sorted(in_flight):
                fut, _, _, task_wave = in_flight[slot_idx]
                with contextlib.suppress(Exception):
                    self._settle_slot_outcome(
                        pool_mod,
                        repo_root,
                        epic_wt,
                        epic_branch,
                        fut.result(),
                        wave=task_wave,
                        merge_lock=merge_lock,
                    )
            raise
        finally:
            executor.shutdown(wait=True)

        if first_error is not None:
            raise first_error
        return not failed and not remaining
```

#### `skills/dev-implementation/resources/scripts/manage_worker_pool.py`

- **Keep:** P1, P2, P3 and P4.
- **P5:** keep the `runner_pid` parameter, the `main_wt=main_wt` argument in the guard call, and the `runner_pid` stamp. Drop the `SLOT_NOT_A_WORKTREE` block.

#### Tests

**`tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`**
- Keep all of A's helper changes.
- Keep A's tests 1, 3, 4, 5, 6, 7 and 8 as A wrote them.
- Drop A's test 2.

**`tests/test_dspf_pool_slug_and_observations_integration.py`**
- Keep `test_runner_owned_working_slot_keeps_its_work_through_init_and_sync`.
- Keep `test_failed_slot_whose_only_untracked_entry_is_a_cache_mount_is_reusable`.
- Drop `test_reset_refuses_a_slot_directory_that_is_not_its_own_worktree`.

**`tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`**
- Imports:
  - commit 1 adds `import signal`;
  - commit 2 adds `import contextlib`, `import threading` and `MagicMock`, as B wrote.
- Keep B's helpers: `_wait_until`, `_pid_alive`, `_kill_group`, `_slot_entry_for`, `_commit_in_slot`, `_PID_THEN_WAIT_CHILD`, `_TIMEOUT_CHILD`, `_CTRL_C_DRIVER`, `_KILLED_RUNNER_DRIVER`.
- Keep these B tests unchanged:
  - `test_runner_records_every_slot_when_a_worker_raises`
  - `test_single_task_batch_records_its_slot_when_the_worker_raises`
  - `test_direct_dispatch_timeout_keeps_text_output_a_stubbed_process_carries`
  - `test_ctrl_c_during_a_main_thread_dispatch_reaps_the_worker`
  - `test_resume_after_the_runner_is_killed_mid_task_judges_the_slot_by_its_git_state`
- Change `test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log`:
  - delete the `@pytest.mark.parametrize("idle_timeout", ...)` line;
  - delete the `idle_timeout: float | None,` parameter;
  - pass `idle_timeout_seconds=None`.
- Replace `test_ctrl_c_while_workers_run_reaps_them_and_records_their_slots` with C-T3.
- Drop `test_sequential_task_exception_is_recorded_before_it_reaches_the_caller`.
- Add C-T1 (commit 1), C-T2 and C-T3 (commit 2).

**C-T1** (commit 1):

```python
def test_spawn_refused_after_a_stop_is_a_cancelled_task_failure_and_the_stop_ends_with_its_scope(
    tmp_path: Path,
) -> None:
    """After a stop signal a new dispatch is cancelled as a task failure, never an unavailable model; the stop ends with its scope."""
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=10, idle_timeout_seconds=None
    )
    probe = [sys.executable, "-c", "print('ran')"]
    holder: list[subprocess.Popen[str] | None] = [None]
    with agy_dispatch.supervise_worker_signals():
        installed, registration = agy_dispatch._install_worker_sigterm_handler(holder)
        try:
            with pytest.raises(KeyboardInterrupt):
                signal.raise_signal(signal.SIGINT)
            cancelled = disp.dispatch(probe[0], probe[1:], "")
            launched = agy_dispatch._execute_launch(
                probe,
                cwd=tmp_path,
                env=dict(os.environ),
                stdin_text="",
                profile=None,
                via_ag_run=False,
                launcher=None,
                active_proc_holder=holder,
            )
        finally:
            agy_dispatch._restore_worker_signal_handlers(installed, registration)
    note = "dispatch cancelled: stopping on SIGINT"
    assert cancelled == (130, "", note)
    assert launched == (130, "", note)
    assert persona_config.classify_dispatch_failure(*cancelled) == "task_failure"
    rc, out, _err = disp.dispatch(probe[0], probe[1:], "")
    assert (rc, out.strip()) == (0, "ran")
```

**C-T2** (commit 2):

```python
_SIG_IGN_TREE_CHILD = """
import os, subprocess, sys, time

pid_dir, task = sys.argv[1], sys.argv[2]
grandchild = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)",
    ],
    start_new_session=True,
)
for name, pid in (("grandchild", grandchild.pid), ("root", os.getpid())):
    tmp = os.path.join(pid_dir, f"{task}.{name}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(str(pid))
    os.replace(tmp, os.path.join(pid_dir, f"{task}.{name}.pid"))
time.sleep(300)
"""

_TWO_WORKER_RUNNER_DRIVER = """
import sys
from pathlib import Path

runner_dir, epic_wt, epic, tree_file, pid_dir = sys.argv[1:6]
sys.path.insert(0, runner_dir)
import lifecycle_runner as lr


def dispatch_a_tree(self, task_slug, worktree_dir=None, dispatcher=None, **_kw):
    (Path(worktree_dir) / "src" / f"{task_slug}.py").write_text("UNFINISHED = 1", encoding="utf-8")
    rc, _out, _err = dispatcher.dispatch(sys.executable, [tree_file, pid_dir, task_slug], "")
    return rc == 0


def run_implementation_only(self, **_kw):
    self.quota_gate = lambda *_a, **_k: 0
    return 0 if self.step_implementation() else 1


lr.LifecycleRunner._execute_single_task = dispatch_a_tree
lr.LifecycleRunner.run = run_implementation_only
sys.exit(lr.main(["--epic", epic, "--root", epic_wt]))
"""


def test_sigterm_on_a_runner_with_two_live_workers_reaps_both_trees_and_resume_keeps_their_slots(
    tmp_path: Path,
) -> None:
    """SIGTERM on a runner whose pool threads run two worker trees ends both trees; both slots keep their work through a resume."""
    epic = "demo_sigterm_two"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    tree_file = tmp_path / "tree.py"
    tree_file.write_text(_SIG_IGN_TREE_CHILD, encoding="utf-8")
    driver_file = tmp_path / "runner_driver.py"
    driver_file.write_text(_TWO_WORKER_RUNNER_DRIVER, encoding="utf-8")
    driver_log = tmp_path / "runner_driver.log"

    def tree_pids() -> list[int]:
        return [int(p.read_text(encoding="utf-8")) for p in pid_dir.glob("*.pid")]

    with driver_log.open("w", encoding="utf-8") as log_fh:
        driver = subprocess.Popen(
            [
                sys.executable,
                str(driver_file),
                str(LIFECYCLE_SCRIPTS),
                str(epic_wt),
                epic,
                str(tree_file),
                str(pid_dir),
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_until(
                lambda: len(tree_pids()) == 2 * len(tasks) or driver.poll() is not None,
                timeout=60,
            )
            assert driver.poll() is None, driver_log.read_text(encoding="utf-8")
            os.kill(driver.pid, signal.SIGTERM)
            driver.wait(timeout=20)
            assert driver.returncode == -signal.SIGTERM, driver_log.read_text(
                encoding="utf-8"
            )
            reaped = tree_pids()
            _wait_until(lambda: not any(_pid_alive(pid) for pid in reaped), timeout=5)
        finally:
            if driver.poll() is None:
                _kill_group(driver.pid)
                driver.wait(timeout=10)
            for pid in tree_pids():
                _kill_group(pid)

    for task in tasks:
        entry = _slot_entry_for(repo, epic, task)
        assert entry["status"] == "working", entry
        assert entry["runner_pid"] == driver.pid
        assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
            encoding="utf-8"
        ) == "UNFINISHED = 1"

    executed: list[str] = []
    resumed = _new_runner(epic_wt, epic)
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        assert not resumed.step_implementation()
    assert executed == []
    assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
    for task in tasks:
        entry = _slot_entry_for(repo, epic, task)
        assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
            encoding="utf-8"
        ) == "UNFINISHED = 1"
```

**C-T3** (commit 2; replaces B's scheduler Ctrl-C test):

```python
@pytest.mark.parametrize("scheduler", ["dag", "batch"])
def test_ctrl_c_while_workers_run_reaps_them_and_records_their_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scheduler: str
) -> None:
    """Ctrl-C while the scheduler waits ends every live worker tree, records each slot, then reaches the caller."""
    epic = f"demo_ctrl_c_{scheduler}"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    exit_codes: list[int] = []

    def dispatch_a_real_child(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = self_r
        assert worktree_dir is not None and dispatcher is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text("STARTED = 1", encoding="utf-8")
        rc, _out, _err = dispatcher.dispatch(
            sys.executable,
            ["-c", _PID_THEN_WAIT_CHILD, str(pid_dir / f"{task_slug}.pid")],
            "",
        )
        exit_codes.append(rc)
        return rc == 0

    def started_pids() -> list[int]:
        texts = [p.read_text(encoding="utf-8").strip() for p in pid_dir.glob("*.pid")]
        return [int(text) for text in texts if text]

    real_wait = lifecycle_runner.wait_futures
    interrupted = threading.Event()

    def ctrl_c_once_both_children_run(fs: Any, *args: Any, **kwargs: Any) -> Any:
        if not interrupted.is_set():
            interrupted.set()
            _wait_until(lambda: len(started_pids()) == len(tasks))
            signal.raise_signal(signal.SIGINT)
        return real_wait(fs, *args, **kwargs)

    monkeypatch.setattr(lifecycle_runner, "wait_futures", ctrl_c_once_both_children_run)
    runner = _new_runner(epic_wt, epic)
    runner.config.timeout_seconds = 30
    runner.config.idle_timeout_seconds = 60.0
    if scheduler == "batch":
        monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])
    started = time.monotonic()
    try:
        with (
            agy_dispatch.supervise_worker_signals(),
            patch.object(
                lifecycle_runner.LifecycleRunner,
                "_execute_single_task",
                autospec=True,
                side_effect=dispatch_a_real_child,
            ),
            pytest.raises(KeyboardInterrupt),
        ):
            runner.step_implementation()
        assert time.monotonic() - started < 15, "workers were awaited, not stopped"
        child_pids = started_pids()
        assert len(child_pids) == len(tasks)
        assert [pid for pid in child_pids if _pid_alive(pid)] == []
        assert len(exit_codes) == len(tasks)
        assert all(rc != 0 for rc in exit_codes), exit_codes
        for task_id in tasks:
            entry = _slot_entry_for(repo, epic, task_id)
            assert entry["status"] == "failed", entry
            assert (Path(entry["path"]) / "src" / f"{task_id}.py").read_text(
                encoding="utf-8"
            ) == "STARTED = 1"
    finally:
        for pid in started_pids():
            _kill_group(pid)
```

After pasting, run `ruff format` on the three epic test files.

### C4. Order of edits, and regression tests

**Commit 1 (finding 1).** Write the tests first and run RED, then the production edits, then GREEN.
1. Dispatch test file: A's helper changes and A's tests 1, 3, 4, 5, 6, 7, 8.
2. Runner test file: `import signal` and C-T1.
3. `agy_dispatch.py`, in this order: E1, E2, E3 (with C-E3a to C-E3e), E4 (C-E4a, E4b, E4c), E5.
4. `lifecycle_runner.py`: A-R1, then C-R3.

**Commit 2 (findings 2 and 3).** Tests first, then RED.
1. Pool test file: the two B tests that stay.
2. Runner test file: the commit 2 imports, B's helpers, the B tests that stay (amended as above), C-T2 and C-T3.
3. `manage_worker_pool.py`: P1, P2, P3, P4, P5 (without the refusal).
4. `lifecycle_runner.py`, in this order: B-R1, B-R2, C-R4, C-R5, B-R6 (`_SlotOutcome` only), B-R7 (lock only), B-R8, B-R9, B-R12, B-R13 with C-R13, B-R14 D1-D7, C-R14.

**Regression tests, and why each fails before its commit.**

*Commit 1:*
- **A1** `test_sigterm_on_the_runner_reaps_an_agy_worker_that_a_pool_thread_dispatched`: no handler exists off the main thread, so the SIG_IGN child still runs after the runner dies.
- **A3** `test_ctrl_c_on_a_main_thread_dispatch_reaps_the_worker_and_still_exits_as_an_interrupt`: KeyboardInterrupt leaves the tree running.
- **A4** `test_stop_signal_never_waits_for_an_attempt_log_lock_held_by_another_thread`: the handler blocks in `write_chunk` on `_AttemptLogStream._lock`, so the 20 s deadline fails.
- **A5** `test_stop_signal_between_fork_and_registration_on_the_main_thread_still_reaps_the_worker`: `SystemExit` is raised inside `Popen.__init__` while the holder is still None, so the forked root survives. After the fix this path also exercises `_finish_deferred_stop`.
- **A6** `test_stop_signal_between_fork_and_registration_on_a_pool_thread_still_reaps_the_worker`: `SIG_DFL` kills the runner and the root survives.
- **A7** `test_error_in_the_supervision_loop_reaps_the_worker_before_the_host_lock_is_released`: the tree is still running when the host lock is unlocked.
- **A8** `test_supervisor_installs_nest_restore_once_and_leave_an_ignored_signal_ignored`: `supervise_worker_signals` does not exist.
- **C-T1**: `supervise_worker_signals` does not exist. Against A's plan as written, it fails on `Failed to spawn process` being classified `model_unavailable`.

*Commit 2 (RED is run on top of commit 1):*
- **C-T2**:
  - before commit 1, both trees survive;
  - on top of commit 1, the entries have no `runner_pid` (KeyError), and without the stamp the resume's `init` and wave-start `sync` hard-reset both slots.
- **C-T3** (dag and batch):
  - dag: the slots stay `working`, because the old scheduler never settles;
  - batch: the old `_run_pool_batch` never calls `wait_futures`, so no SIGINT is sent; the workers run until the 30 s timeout and `pytest.raises` fails.
- **`test_runner_records_every_slot_when_a_worker_raises`** (6 cases): the slots stay `working` and the sibling's commit is not merged.
- **`test_single_task_batch_records_its_slot_when_the_worker_raises`** (3 cases): the slot stays `working`.
- **`test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log`** (2 communicate cases): the old code returns `124, "", …`, so stdout is empty.
- **`test_direct_dispatch_timeout_keeps_text_output_a_stubbed_process_carries`**: stdout is empty.
- **`test_ctrl_c_during_a_main_thread_dispatch_reaps_the_worker`** (2 cases): the old `except Exception` lets KeyboardInterrupt pass, so the worker survives.
- **`test_resume_after_the_runner_is_killed_mid_task_judges_the_slot_by_its_git_state`** (2 cases): the entry has no `runner_pid` (KeyError), and the dirty case is wiped on resume.
- **`test_runner_owned_working_slot_keeps_its_work_through_init_and_sync`**: `sync_slot` rejects the `runner_pid` keyword with a TypeError.
- **`test_failed_slot_whose_only_untracked_entry_is_a_cache_mount_is_reusable`**: `?? node_modules` counts as work, so the call raises `PoolError`.

### C5. Scoped commands

Every command uses `/usr/bin/timeout 300`. If one hits the limit, split it by file.

**Run alone.** These spawn process trees with deadlines of a few seconds or less. Run them one at a time, with nothing heavy beside them: no `-n`, no `verify.sh`.

```bash
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_dispatch_supervision_and_telemetry_integration.py -k "pool_thread_dispatched or ctrl_c_on_a_main_thread or attempt_log_lock_held_by_another or between_fork_and_registration or error_in_the_supervision_loop or supervisor_installs_nest"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_dispatch_supervision_and_telemetry_integration.py -k "not (pool_thread_dispatched or ctrl_c_on_a_main_thread or attempt_log_lock_held_by_another or between_fork_and_registration or error_in_the_supervision_loop or supervisor_installs_nest)"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "spawn_refused_after_a_stop or worker_raises or ctrl_c or timeout_keeps or killed_mid_task or two_live_workers"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "not (spawn_refused_after_a_stop or worker_raises or ctrl_c or timeout_keeps or killed_mid_task or two_live_workers)"
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_erif_runner_isolation_and_preflight_integration.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_pwd_dispatch_wave.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_v142_task_contract_and_dispatch.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_lifecycle_runner.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py
```

**May run two at a time**, beside each other or beside lint, but never beside the commands above.

```bash
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_fpg_agy_dispatch.py tests/test_fpg_dispatch_and_quota.py tests/test_fpg_runner_personas.py tests/test_fpg_set_provider_model_profile.py tests/test_lte_headless_flags.py tests/test_lte_token_report.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_awso_subprocess_env_isolation.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_phase2b_cli_and_stage4.py tests/test_pcb_runner_integration.py tests/test_g4t_pre_review_gate.py tests/test_urc_lifecycle_runner_review_config.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_trc_runner_and_acceptance.py tests/test_token_throttling_acceptance.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_dspf_pool_slug_and_observations_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_trc_worker_pool_triage.py tests/test_plq_worker_pool_polyglot.py
timeout 300 python3 -m pytest -q --tb=short -p no:cacheprovider tests/test_v142_pool_and_rust_cache.py tests/test_phase1b_pool_and_envelopes.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_ohk_worktree_and_pool.py tests/test_awso_worktree_gc_and_disk_guard.py
ruff check scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_dspf_pool_slug_and_observations_integration.py
ruff format --check tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_dspf_pool_slug_and_observations_integration.py
mypy scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py --ignore-missing-imports --follow-imports=silent
```

**RED runs.**
- Commit 1: the first "Run alone" command (7 failures), plus the third command with `-k spawn_refused_after_a_stop` (1 failure).
- Commit 2:
  - the third command with `-k "worker_raises or ctrl_c or timeout_keeps or killed_mid_task or two_live_workers"` (19 failures);
  - the pool command with `-k "runner_owned_working_slot or cache_mount_is_reusable"` (2 failures).

**GREEN runs.**
- After commit 1: every command except the two pool commands.
- After commit 2: every command.
- The commands newly in scope compared with A and B:
  - the `fam` suites, because they call `main()` in-process;
  - `test_v142_task_contract_and_dispatch.py`, which wraps `agy_dispatch.subprocess.Popen`;
  - the remaining callers of `ModelDispatcher` and `run_on_pool`.

### C6. Commits

Two commits. Each one stands alone:
- Commit 1 touches only the spawn statement in the runner's `dispatch`, and its tests need no commit 2 code.
- Commit 2's RED fails on top of commit 1.

```text
[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Reap every dispatched worker tree on a stop signal

- Add one process-wide supervisor for SIGTERM, SIGHUP and SIGINT
- Open the supervisor scope in the lifecycle runner entry point
- Report a spawn refused during a stop as a cancelled task
- Reap the worker tree on any error in the agy supervision loop
```

```text
[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Record every pool slot and keep timed-out output

- Settle every worker outcome before a scheduler returns or re-raises
- Stamp runner-owned slots and judge them by git state before a reset
- Keep both streams of a timed-out direct dispatch
- Reap the direct dispatch tree on errors and interrupts
```

### C7. Residual risks Part C adds or changes

The other residual risks are A's R1, R3, R4, R5, R7, R8, R10 and R11, and B's residuals 1-3, 5, 6, 8, 9 and 10.

- **RC-1: a Ctrl-C settlement can still wait.**
  - A worker thread may be inside a `subprocess.run` nobody supervises, or polling an `agy-direct-<host>.lock` that another process holds (`agy_dispatch.py:1961-1971`, up to 1800 s).
  - A second Ctrl-C abandons settlement; the slots stay `working` with `runner_pid`. Interpreter exit still joins those threads.
  - SIGTERM is not affected.
- **RC-2: a scheduler exception not caused by a signal** waits until the running workers' own limits end them, then settles them. There is no stop that other threads can call.
- **RC-3: an auto registration can outlive its process.** If a root's `returncode` is still unset after `_terminate_pgid_safely`'s 0.5 s wait, the registration stays. A later Ctrl-C at the Principal Review prompt then cancels the rest of that run's dispatches, and they show as `dispatch cancelled`.
- **RC-4: round 1 residual 5 stays open.** A reset in a slot directory that is not its own worktree still acts on the enclosing checkout.
- **RC-5: after SIGTERM or SIGHUP, a dirty slot halts the resume** with `SLOT_PRESERVED_FAILED` until `finalize-slot --resume-merge` or `sync --force-reset` is run. A clean slot is reused automatically.
- **Respecting an inherited `SIG_IGN` (A, section 3) stays.** It is not a Role 1.0 halt.
  - Overriding it would let `main()` turn the hangup of every `nohup` runner into a stop.
  - An ignored signal is never delivered, so no tree is orphaned. The HLD invariant (`dispatch_supervision_pool_and_full_auto_safety.md:147`) still holds.

## Part A: finding 1

## Fix plan, cross-model review round 2, finding 1: signal supervision for threaded dispatch

Status: PLANNED. Reviewed code `a57ac23b`; line evidence at `f125cd1e` (the same for these files). Halt criteria: none.

### Files and functions this plan edits

| File | Symbol | Change |
|---|---|---|
| `scripts/agy_dispatch.py` | `_AttemptLogStream.fileno` | new method |
| | `_command_preview` | new; extracted from `_terminate_process_group`, which now calls it (no behaviour change) |
| | `_SUPERVISED_SIGNAL_NAMES`, `_SPAWN_SETTLE_SECONDS`, `_TEARDOWN_WAIT_SECONDS`, `_SUPERVISOR_POLL_SECONDS`, `_SupervisedWorker`, `_WorkerSupervisor`, `_SUPERVISOR` | new |
| | `supervise_worker_signals`, `spawn_supervised` | new public helpers |
| | `_execute_launch` | spawn through the supervisor; end the tree on any exception |
| | `_install_worker_sigterm_handler`, `_restore_worker_signal_handlers` | rewritten as thin wrappers over the supervisor |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `main` | process entry point opens `supervise_worker_signals()` |
| | `ModelDispatcher._terminate_pgid_safely` | non-int PID guard |
| | `ModelDispatcher.dispatch` (outside the brief's list, reason below) | the `subprocess.Popen` statement, and the first line of the two blocks whose body starts with `err_msg = f"Process execution error: {exc}"` (L1361, L1454) |
| `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | `_run_child_with_deadline` | new `signum` parameter |
| | new helpers and 8 new tests | |

`ModelDispatcher.dispatch` reason: the runner starts claude, codex and kiro workers with its own `subprocess.Popen` (`lifecycle_runner.py:1293-1303`) on pool threads. If those workers are not registered, SIGTERM still orphans them and the class stays open. These edits leave the `except subprocess.TimeoutExpired:` block (L1348-1359), the timeout and idle block (L1418-1437) and all output handling alone; the other planner owns those. **Coordination:** if the other planner also edits the `except Exception` block after the `TimeoutExpired` block, keep `self._terminate_pgid_safely(proc)` as its first statement.

Not changed: `scripts/_process_safety.py`, `scripts/dev_config.py`, the HLD, the BDD suite, `.agents/quality/**`, `shared-contracts/`, and every test file that existed before the epic.

### 1. Verdict

**Finding 1: Valid.**

- `scripts/agy_dispatch.py:1336-1337`: `_install_worker_sigterm_handler` returns `(False, None)` off the main thread, and the runner installs no handler (no `signal.signal` call anywhere in `lifecycle_runner.py`).
- How threaded dispatch reaches it: `lifecycle_runner.py:4867-4873` (batch of 2 or more tasks) and `:5001-5136` (DAG) → `run_in_slot` → `_execute_single_task` → `_dispatch_persona` (`:2105`) → `ModelDispatcher.dispatch` (`:1266`) → `_dispatch_via_pool` (`:1280`, `:1169`) → `run_on_pool` → `_run_leased_attempt` (`agy_dispatch.py:1619`) or `_dispatch_direct_non_pool` (`:1420`). Neither installs anything off the main thread. The runner's own non-agy spawn (`lifecycle_runner.py:1293-1303`) never had any handling.
- Own probe, standalone in the scratchpad, using the real path (`run_on_pool` inside a `ThreadPoolExecutor` thread, a stub agy that starts a `sleep 300` child, then SIGTERM to the supervisor):
  - Pooled: the supervisor exits with `-15` and the worker tree stays alive. `agy_profile_leases.json` keeps a lease row with the dead supervisor's PID.
  - Empty pool: the supervisor exits with `-15`, and `agy-direct-p1.lock` can be acquired while the tree still runs.
- Governing lines:
  - HLD `dispatch_supervision_pool_and_full_auto_safety.md:147`: SIGTERM and SIGHUP reap the tree, with the warning recorded "before releasing locks/leases".
  - Design `2026-12-18-...-design.md:55`: reap on SIGTERM and SIGHUP. `:93-94`: supervision-loop guard → REAP. `:166`. `:231`: at most 1.5 s per tree.
  - task_03 `:25`: the host lock is released "strictly after terminate_process_tree()". Decisions Already Made `:129`: unlock "strictly after child reaping completes". `:131`: install SIGTERM and SIGHUP in `_install_worker_sigterm_handler`; record the warning before releasing the lease or lock.
  - BDD DSPF-FR-03 (c), `bdd_scenarios.md:151`.
- **Merge base `54d2ef73`:** the main-thread-only return came with `87e56bc3` (on main, 2026-12-03), and the runner already dispatched through `run_on_pool` from executor threads (base `lifecycle_runner.py:999, 4487, 4609`). So orphaning on SIGTERM predates the epic. The epic added three things on top:
  - the `agy-direct-<host>.lock`, which the kernel now drops while the orphan runs;
  - SIGHUP handling;
  - the frozen promise to reap before releasing locks and leases, which this path breaks.

Same class, found while tracing, closed by the same redesign:

- **A. An exception in the supervision loop.** `_execute_launch`'s `finally` (`agy_dispatch.py:1201-1202`) only clears the holder. The callers then release the lease (`:1832`) and the host lock (`:2012-2016`) while the tree runs. Already at the merge base.
- **B. Ctrl-C on a main-thread dispatch.** SIGINT is not handled, so KeyboardInterrupt takes the same `finally`: orphan, and ownership released. Already at the merge base.
- **C. A signal between `Popen()` returning and `active_proc_holder[0] = proc`** (`:947-969`). The handler sees `None`, raises, and the worker is orphaned. Already at the merge base.
- **D. The handler writes the cleanup warning through `log_stream.write_chunk`** (`:593-596`, reached from `:1342`). That takes `_AttemptLogStream._lock` (`:318`), which the pipe-reader threads hold (`:337`), and writes to the buffered file the interrupted frame may be writing to. Came with the epic (task_03 warning; `5df55584` RLock).
- **E. Runner non-agy path errors** (`lifecycle_runner.py:1360-1370`, `:1453-1463`) return without ending the tree. Already at the merge base.

This is not the same defect as any round-1 finding. The shared class is "a worker tree outlives its dispatcher's ownership". One invariant closes it, instead of a patch per path.

### 2. What a user of the kit sees today

- **Runner wave of 2 or more tasks (or the DAG scheduler).** Closing the terminal or IDE (SIGHUP), `kill <pid>`, or a wrapper timeout (SIGTERM) ends `lifecycle_runner.py` at once. Each slot's agy or claude worker keeps running and keeps editing its slot. Then:
  - The `agy-direct-<host>.lock` is free, so a resumed run or a manual `dispatch` starts a second agy on the same host profile beside the orphan. That collision is exactly what the lock exists to prevent.
  - Pool leases name the dead runner PID and are purged on the next acquire (`agy_profile_pool.py:514-528`). The profile is handed out again while the orphan still uses it, unless `pgrep -f antigravity_homes/<p>/` (`:811-814`) happens to match it.
  - Slots stay `working`.
- **Ctrl-C on `dev_config.py dispatch`** returns the prompt while the worker keeps running and the lock or lease is free.
- **Ctrl-C on a threaded runner** appears to hang until every worker ends (up to `timeout_seconds`, 1800 s). A second Ctrl-C leaves orphans.

### 3. Root-cause fix: one process-wide worker supervisor

#### Invariant

1. Every worker tree is registered before its fork and stays registered until it is gone.
2. A dispatcher releases its lease, host lock or cwd write lock only after the `release()` of its registration. The existing `finally` order guarantees this: `_restore_worker_signal_handlers` runs before `_pool.release` (`agy_dispatch.py:1650` → `:1832`) and before `flock(LOCK_UN)` (`:1446` → `:2012`).
3. On SIGTERM, SIGHUP or Ctrl-C, the main-thread handler ends every registered tree (snapshot, SIGTERM, bounded grace, SIGKILL through `terminate_process_tree`) before the process exits or unwinds.

#### Decisions

- **Where it lives.** One module-level `_SUPERVISOR` in `scripts/agy_dispatch.py`. Every loader shares the same module instance:
  - `lifecycle_runner.py:51` imports `agy_dispatch`;
  - `_load_kit_module` (`lifecycle_runner.py:297-300`) and `dev_config._load_module_by_path` (`dev_config.py:37-39`) both reuse `sys.modules`.
- **Who installs.** Only the main thread can call `signal.signal`.
  - The runner's entry point `main()` opens `supervise_worker_signals()` for the whole run.
  - `dev_config dispatch` still installs through `_install_worker_sigterm_handler` on its own main thread.
  - Installs are depth-counted. The outermost install saves the previous handlers and installs one bound handler. Nested installs only increment the count. The outermost uninstall restores the saved handlers and clears the stop state.
  - An install from a worker thread never touches handlers.
- **Registration.**
  - On the agy paths, `_install_worker_sigterm_handler(holder, ...)` registers the worker before `_execute_launch` runs.
  - `_SUPERVISOR.spawn(factory, holder)` registers an unknown holder itself, flagged `auto`. This covers direct `_execute_launch` calls and the runner's `spawn_supervised`.
  - Explicit registrations are released by `_restore_worker_signal_handlers`, which is already in every caller's `finally`. `auto` registrations are pruned once their Popen has a `returncode`.
- **Spawn window.** `spawn()` sets `spawning=True` before it checks `stop_signum`, then forks, stores `holder[0]`, and clears `spawning`. Either the handler sees the spawn or the spawn sees the stop.
  - Main-thread registration still spawning: the handler records the stop and returns. `spawn()` completes the stop as soon as `Popen()` returns.
  - Pool-thread registration still spawning: the handler waits for it (at most `_SPAWN_SETTLE_SECONDS` = 2.0 s), then ends the tree.
  - A spawn that finishes after the handler has passed it ends its own tree and raises `OSError`, which takes the caller's existing spawn-failure branch.
  - After a stop, `spawn()` refuses to fork.
- **What the handler may touch.**
  - Allowed: reads of `proc.pid` and `proc.returncode` (never `poll()`, `wait()` or `communicate()`); set and attribute operations, which are atomic under the GIL; `_ps.terminate_process_tree`, which uses a fresh `ps` Popen and `os.kill`/`os.killpg`; `os.write` to the attempt log's raw fd; `list.append`.
  - Not allowed: any lock, any buffered file, any log-stream method.
  - This means the `5df55584` deadlock (waiting on the `_waitpid_lock` that the interrupted frame holds) cannot recur. Nor can a pipe-reader thread that holds `_AttemptLogStream._lock` block the handler.
- **How the process ends.** The exit status stays as it is today.
  - **The main thread is inside a dispatch.** That means a registration made by `_install_worker_sigterm_handler` on the main thread exists, which is the only case where a handler is installed today. SIGTERM or SIGHUP then raises `SystemExit(128+signum)` after teardown, so that dispatch's `finally` blocks release its lease or lock. Exit 143 or 129, as today.
  - **Otherwise** (a threaded runner, or the runner's own main-thread spawn):
    - If the previous handler is a Python callable, call it. For SIGINT that is `default_int_handler`, which raises KeyboardInterrupt, as today.
    - If it was `SIG_DFL`, restore `SIG_DFL` and send the signal again. The process dies by it: `-15` or `-1`, as today.
    - Why re-send instead of `SystemExit` for a threaded runner:
      - The runner dies by the signal today.
      - `subprocess.run` on the main thread SIGKILLs its child on any exception, so `run_external_review.py` would lose its own teardown.
      - `executor.__exit__` would wait for the worker threads.
    - The kernel then frees the flock, and the lease is freed by PID liveness (`agy_profile_pool.py:514-528`). Both happen after the trees are gone.
  - **No worker registered** (the registry is empty after pruning): the previous disposition is used directly and no stop state is set. Idle behaviour is unchanged, and the runner's `input()` prompt (`lifecycle_runner.py:4138`) still catches Ctrl-C and continues.
  - **A repeated signal** is ignored while teardown runs. After teardown it exits again; with re-sending, immediately.
- **Ignored signals.** A signal whose disposition is `SIG_IGN` at the outermost install stays ignored (`nohup`, background jobs). Without this rule, `main()` would turn a `nohup`'d runner's hangup into a stop. This is how this plan reads task_03 `:131`: the handlers are installed as decided, but an inherited ignore is not overridden. It also changes one current epic behaviour: today a hangup tears down a `nohup`'d `dev_config dispatch` and exits 129; after this change the hangup is ignored, as `nohup` asked. If Role 1.0 reads `:131` as "override SIG_IGN too", drop the `SIG_IGN` check for SIGTERM and SIGHUP only. The runner would then stop on a hangup even under `nohup`.
- **SIGINT** is handled in addition to SIGTERM and SIGHUP. The HLD names SIGTERM and SIGHUP; this adds Ctrl-C and changes neither. Without it, Ctrl-C on a pool-thread dispatch stays wrong.

#### Shutdown bound

- **Handler time** is at most 1.5 s × (live registered trees) + 2.0 s × (pool-thread spawns in flight).
  - 1.5 s is `terminate_process_tree`'s own deadline: `grace_seconds=1.0` plus 0.5 s (`_process_safety.py:335-343`, design `:231`).
  - Trees are ended one after another, because each needs its own pre-SIGTERM snapshot (LCD-1).
  - Live trees are at most the runner's pool size, `max(2, largest wave)` (`lifecycle_runner.py:5377`). With 2 slots that is at most 3 s; with 4 slots, at most 6 s.
- **After the handler:** a threaded runner exits immediately. A main-thread dispatch unwinds (`_pool.release`, `flock(LOCK_UN)`, log close), which takes milliseconds.
- **Owner threads** wait at most `_TEARDOWN_WAIT_SECONDS` = 2.0 s in `release()`.

#### Exact edits: `scripts/agy_dispatch.py`

**E1.** In `_AttemptLogStream`, after `open_file`:

```python
    def fileno(self) -> int | None:
        return self._fh.fileno() if self._fh is not None else None
```

**E2.** Before `_terminate_process_group`, add the helper below. Inside `_terminate_process_group`, replace the `raw_args` and `cmd_preview` lines (L582-587) with `cmd_preview = _command_preview(proc)`.

```python
def _command_preview(proc: subprocess.Popen[str]) -> str:
    raw_args = getattr(proc, "args", "")
    return (
        " ".join(str(x) for x in raw_args)
        if isinstance(raw_args, (list, tuple))
        else str(raw_args or "")
    )
```

**E3.** After `_terminate_process_group` (after L605), add:

```python
_SUPERVISED_SIGNAL_NAMES: tuple[str, ...] = ("SIGTERM", "SIGHUP", "SIGINT")
# Longest wait for a pool thread's Popen() to return before its tree is ended.
_SPAWN_SETTLE_SECONDS: float = 2.0
# Longest wait in release() for the handler to finish a tree; above terminate_process_tree's 1.5 s.
_TEARDOWN_WAIT_SECONDS: float = 2.0
_SUPERVISOR_POLL_SECONDS: float = 0.02


@dataclass(eq=False)
class _SupervisedWorker:
    """One worker tree registered with `_SUPERVISOR`; `holder[0]` is its Popen once started."""

    holder: list[subprocess.Popen[str] | None]
    owner_ident: int
    log_stream: _AttemptLogStream | None = None
    log_fd: int | None = None
    warnings_sink: list[str] | None = None
    raises_system_exit: bool = False
    auto: bool = False
    spawning: bool = False
    claimed: bool = False
    finished: bool = False


class _WorkerSupervisor:
    """Main-thread owner of SIGTERM, SIGHUP and SIGINT for every worker tree this process starts.

    Python runs signal handlers only on the main thread, so dispatches on worker threads
    register here instead. A worker is registered before its fork and released after its tree
    is gone, so a lease or lock freed after `release()` never outlives the tree. The handler
    only signals trees by PID and writes with `os.write`: it never waits on a Popen, takes a
    lock, or touches a buffered file that an interrupted frame or a worker thread may hold.
    """

    def __init__(self) -> None:
        self._workers: set[_SupervisedWorker] = set()  # add/discard are atomic under the GIL
        self._depth = 0  # main thread only
        self._previous: dict[int, Any] = {}  # main thread only
        self.stop_signum: int | None = None
        self.teardown_done = False

    def install(self) -> bool:
        if threading.current_thread() is not threading.main_thread():
            return False
        if self._depth == 0:
            handler = self._on_signal  # one bound object, so every signal shares it
            for name in _SUPERVISED_SIGNAL_NAMES:
                sig = getattr(signal, name, None)
                if sig is None:
                    continue
                current = signal.getsignal(sig)
                if current is signal.SIG_IGN:  # nohup or a background job: keep it ignored
                    continue
                self._previous[sig] = signal.SIG_DFL if current is None else current
                signal.signal(sig, handler)
        self._depth += 1
        return True

    def uninstall(self) -> None:
        if self._depth == 0:
            return
        self._depth -= 1
        if self._depth:
            return
        for sig, previous in self._previous.items():
            signal.signal(sig, previous)
        self._previous.clear()
        self.stop_signum = None
        self.teardown_done = False

    def register(
        self,
        holder: list[subprocess.Popen[str] | None],
        *,
        log_stream: _AttemptLogStream | None = None,
        warnings_sink: list[str] | None = None,
        raises_system_exit: bool = False,
        auto: bool = False,
    ) -> _SupervisedWorker:
        self._prune_reaped()
        worker = _SupervisedWorker(
            holder=holder,
            owner_ident=threading.get_ident(),
            log_stream=log_stream,
            log_fd=log_stream.fileno() if log_stream is not None else None,
            warnings_sink=warnings_sink,
            raises_system_exit=raises_system_exit,
            auto=auto,
        )
        self._workers.add(worker)
        return worker

    def release(self, worker: _SupervisedWorker) -> None:
        """Unregister `worker` once a handler teardown of its tree, if one started, has finished."""
        deadline = time.monotonic() + _TEARDOWN_WAIT_SECONDS
        while worker.claimed and not worker.finished and time.monotonic() < deadline:
            time.sleep(_SUPERVISOR_POLL_SECONDS)
        self._workers.discard(worker)

    def spawn(
        self,
        factory: Callable[[], subprocess.Popen[str]],
        holder: list[subprocess.Popen[str] | None],
    ) -> tuple[subprocess.Popen[str], _SupervisedWorker]:
        """Start `factory()` as `holder`'s registered worker; refuse once a stop signal arrived."""
        worker = next((w for w in tuple(self._workers) if w.holder is holder), None)
        if worker is None:
            worker = self.register(holder, auto=True)
        # Set before the stop check: the handler then sees this spawn, or the spawn sees the stop.
        worker.spawning = True
        try:
            if self.stop_signum is not None:
                raise OSError(f"worker not started: stopping on signal {self.stop_signum}")
            proc = factory()
            holder[0] = proc
        finally:
            worker.spawning = False
        signum = self.stop_signum
        if signum is not None:
            self._stop_late_spawn(worker, proc, signum)
        return proc, worker

    def _stop_late_spawn(
        self, worker: _SupervisedWorker, proc: subprocess.Popen[str], signum: int
    ) -> None:
        """A stop signal landed while `proc` was starting: finish the stop before anything uses it."""
        if threading.current_thread() is threading.main_thread() and not self.teardown_done:
            self._complete_stop(signum, None)  # the handler deferred to this spawn
        _terminate_process_group(
            proc, log_stream=worker.log_stream, warnings_sink=worker.warnings_sink
        )
        raise OSError(f"worker stopped at start: stopping on signal {signum}")

    def _on_signal(self, signum: int, frame: FrameType | None) -> None:
        if self.stop_signum is not None:
            if self.teardown_done:
                self._exit_for(signum, frame)
            return  # a stop is already ending trees or waiting for a main-thread spawn
        self._prune_reaped()
        if not self._workers:
            self._chain(signum, frame)  # no worker: exactly what the process did before
            return
        self.stop_signum = signum
        main_ident = threading.main_thread().ident
        if any(w.spawning and w.owner_ident == main_ident for w in tuple(self._workers)):
            return  # the main thread is inside Popen(); spawn() completes the stop
        self._complete_stop(signum, frame)

    def _complete_stop(self, signum: int, frame: FrameType | None) -> None:
        self._teardown_all()
        self.teardown_done = True
        self._exit_for(signum, frame)

    def _teardown_all(self) -> None:
        main_ident = threading.main_thread().ident
        while True:
            pending = [w for w in tuple(self._workers) if not w.claimed]
            if not pending:
                return
            for worker in pending:
                settle_by = time.monotonic() + _SPAWN_SETTLE_SECONDS
                while (
                    worker.spawning
                    and worker.owner_ident != main_ident
                    and time.monotonic() < settle_by
                ):
                    time.sleep(_SUPERVISOR_POLL_SECONDS)
                worker.claimed = True  # before reading holder[0]; release() relies on it
                proc = worker.holder[0]
                if proc is not None and proc.returncode is None and isinstance(proc.pid, int):
                    term_res = _ps.terminate_process_tree(
                        proc.pid, grace_seconds=1.0, root_command=_command_preview(proc)
                    )
                    warning = _format_tree_cleanup_warning(term_res)
                    if warning is not None:
                        if worker.warnings_sink is not None:
                            worker.warnings_sink.append(warning)
                        if worker.log_fd is not None:
                            with contextlib.suppress(OSError):
                                os.write(worker.log_fd, f"\n{warning}\n".encode("utf-8", "replace"))
                worker.finished = True

    def _exit_for(self, signum: int, frame: FrameType | None) -> None:
        if signum != signal.SIGINT and any(w.raises_system_exit for w in tuple(self._workers)):
            raise SystemExit(128 + signum)  # a main-thread dispatch unwinds and frees its lease or lock
        self._chain(signum, frame)

    def _chain(self, signum: int, frame: FrameType | None) -> None:
        previous = self._previous.get(signum, signal.SIG_DFL)
        if callable(previous):
            previous(signum, frame)
            return
        signal.signal(signum, signal.SIG_DFL)  # die by the signal, as without a supervisor
        os.kill(os.getpid(), signum)

    def _prune_reaped(self) -> None:
        for worker in tuple(self._workers):
            proc = worker.holder[0]
            if worker.auto and proc is not None and proc.returncode is not None:
                self._workers.discard(worker)


_SUPERVISOR = _WorkerSupervisor()


@contextlib.contextmanager
def supervise_worker_signals() -> Iterator[None]:
    """Own SIGTERM, SIGHUP and SIGINT on the main thread while worker threads dispatch."""
    installed = _SUPERVISOR.install()
    try:
        yield
    finally:
        if installed:
            _SUPERVISOR.uninstall()


def spawn_supervised(
    factory: Callable[[], subprocess.Popen[str]],
) -> subprocess.Popen[str]:
    """Start a worker through `factory` as a supervised tree; raises OSError after a stop signal."""
    proc, _worker = _SUPERVISOR.spawn(factory, [None])
    return proc
```

The supervisor must never call `poll()`. `tests/test_lifecycle_runner.py:351-354` gives its mock Popen exactly two `poll` results.

**E4.** In `_execute_launch`:

- **a.** Inside the existing `try:` (L946-957), replace `proc = subprocess.Popen(argv, ..., start_new_session=True,)` with the call below. Keep both `except FileNotFoundError` and `except OSError` unchanged; a refused or stopped spawn arrives as `OSError`.

  ```python
        proc, supervised = _SUPERVISOR.spawn(
            lambda: subprocess.Popen(
                argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.PIPE if use_stdin_pipe else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,
            ),
            active_proc_holder,
        )
  ```

- **b.** Delete `active_proc_holder[0] = proc` (L969).
- **c.** Between the `except subprocess.TimeoutExpired:` block (ending L1200) and `finally:` (L1201), add:

  ```python
    except BaseException:
        # An error in this thread, or SystemExit/KeyboardInterrupt from the supervisor on the
        # main thread: end the tree before the caller frees its lease or host lock.
        if not supervised.claimed:
            _terminate_process_group(
                proc, log_stream=log_stream, warnings_sink=teardown_warnings
            )
        raise
  ```

**E5.** Replace `_install_worker_sigterm_handler` and `_restore_worker_signal_handlers` (L1326-1371) with:

```python
def _install_worker_sigterm_handler(
    holder: list[subprocess.Popen[str] | None],
    *,
    log_stream: _AttemptLogStream | None = None,
    warnings_sink: list[str] | None = None,
) -> tuple[bool, Any]:
    """Register `holder`'s worker with the supervisor; on the main thread also install its SIGTERM/SIGHUP/SIGINT handler.

    Returns (installed, registration); pass both to `_restore_worker_signal_handlers` once the worker ends.
    """
    installed = _SUPERVISOR.install()
    registration = _SUPERVISOR.register(
        holder,
        log_stream=log_stream,
        warnings_sink=warnings_sink,
        raises_system_exit=installed,
    )
    return installed, registration


def _restore_worker_signal_handlers(installed: bool, previous: Any) -> None:
    if isinstance(previous, _SupervisedWorker):
        _SUPERVISOR.release(previous)
    if installed:
        _SUPERVISOR.uninstall()
```

#### Exact edits: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`

**R1.** In `main()`, wrap everything from `if args.epics:` (L8925) to the end of `return runner.run(...)` (L8947) in the block below, indenting the existing lines one level and changing nothing else:

```python
    # Worker threads cannot install signal handlers. Own SIGTERM, SIGHUP and SIGINT here, on
    # the main thread, so a stop ends every dispatched worker tree before the process exits.
    with _agy_dispatch().supervise_worker_signals():
        if args.epics:
            ...
        runner = LifecycleRunner(root=args.root, epic_slug=args.epic, config=cfg)
        return runner.run(...)
```

**R2.** In `ModelDispatcher._terminate_pgid_safely`, directly after `pgid = proc.pid`, add:

```python
        if not isinstance(pgid, int) or pgid <= 1:
            return
```

**R3.** In `ModelDispatcher.dispatch`:

- Replace `proc = subprocess.Popen(cmd, cwd=self.worktree_dir, env=launch_env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,)` with `proc = _agy_dispatch().spawn_supervised(lambda: subprocess.Popen(...same arguments...))`. Keep both `except` branches.
- In each of the two blocks whose body starts with `err_msg = f"Process execution error: {exc}"` (L1361, L1454), insert `self._terminate_pgid_safely(proc)` as the first statement.

### 4. Failure-path matrix

**Paths (columns):**

- **P1:** `run_on_pool` pooled attempt on the main thread. Used by `dev_config dispatch`, every `dispatch-wave` child, and the runner's one-task batch (`lifecycle_runner.py:4864`). Ownership: a profile lease, plus the cwd write lock in `dev_config`.
- **P2:** `run_on_pool` with an empty pool, direct agy, on the main thread. Ownership: `agy-direct-<host>.lock`, plus the cwd write lock.
- **P3:** `run_on_pool` non-agy direct, on the main thread. Ownership: the cwd write lock only.
- **P4:** the runner's `ModelDispatcher` → `run_on_pool` (P1 or P2 logic) on a pool thread. Ownership: a lease or host lock, plus the slot.
- **P5:** the runner's `ModelDispatcher.dispatch` with its own Popen (claude, codex, kiro), on a pool thread or the main thread. Ownership: the slot.

**Two notes that apply to every row:**

- **Uncommitted work:** no dispatch path commits or resets anything, before or after this fix. A reaped worker's edits stay in its cwd or slot.
- **Slot status for P4 and P5:** the runner writes it after the dispatch returns, which is the other planner's area. Where the process dies by a signal, the slot stays `working`, and the other planner's resume guard decides what happens to it.

| End path | P1-P3 (main thread) | P4 (pool thread, `run_on_pool`) | P5 (runner's own Popen) |
|---|---|---|---|
| Success / non-zero exit | Root exited on its own; ownership freed after return; log with footer, DispatchResult. Unchanged. | Same. Unchanged. | Root exited; runner task log written after return. Unchanged. |
| Hard timeout | Owner reaps the tree (≤ 1.5 s), then frees ownership; log has the timeout and any cleanup warning. Unchanged. | Same. | `_terminate_pgid_safely` reaps; the output loss is the other planner's finding 3. |
| Idle stall | As hard timeout. Unchanged. | Same. | Poll branch: reaped, partial output kept. Unchanged. |
| Low disk | Reaped before release (round 1). Unchanged. | Same. | Not applicable (no disk floor on this path). |
| Exception in the worker thread | Before ✗: tree runs on; callers' `finally` frees lease and lock. After ✓: `except BaseException` reaps and logs, re-raises, then ownership is freed. | Same as P1-P3. | Before ✗: returns 1 with the tree running. After ✓: `_terminate_pgid_safely(proc)` first. |
| Process fails to start | No tree; 127 or 1; ownership freed. Unchanged; a spawn refused after a stop returns the same `1` and message. | Same. | Same (`Failed to spawn process: ...`). |
| SIGTERM | Before: handler reaps, exit 143, ownership freed after ✓. But ✗ the handler can block on the log lock a reader thread holds, and ✗ a signal in the spawn window orphans the worker. After ✓: supervisor reaps without locks (warning via `os.write`), spawn window deferred, exit 143, ownership freed after. | Before ✗: no handler; runner dies `-15`; tree orphaned; the kernel drops the flock and the lease is purgeable at once; log has no footer. After ✓: reaped (≤ 1.5 s per tree), SIGTERM re-sent, `-15`; flock and lease freed by process death after the trees are gone; log has any warning, no footer. | Before ✗: orphan, `-15`. After ✓: reaped, `-15`; output held in memory is lost, as today (R8). |
| SIGHUP | As SIGTERM, with 129 / `-1`. Under `nohup`: before ✗, a hangup tore down a `nohup`'d dispatch; after, it is ignored. | As SIGTERM; ignored under `nohup` both before and after. | As P4. |
| Ctrl-C (SIGINT) | Before ✗: KeyboardInterrupt, tree orphaned, ownership freed, `-2`. After ✓: reaped, then KeyboardInterrupt, `-2`, ownership freed after. | Before ✗: runner waits in `executor.__exit__` for workers (up to 1800 s); a repeated Ctrl-C orphans them. After ✓: with at least one registered worker, all are reaped, then KeyboardInterrupt; pool threads see dead roots, later spawns are refused, exit `-2`. With none registered at that instant: KeyboardInterrupt as today (R6). | As P4 on a pool thread; as P1-P3 on the main thread. |
| SIGKILL (cannot be handled) | Orphan (R1). | Orphan (R1). | Orphan (R1). |

**`dispatch-wave`:** each child is a P1-P3 process. The parent (`dev_config.py:2673-2695`) forwards SIGINT and SIGTERM to the children with `terminate()`, so each child reaps its tree and exits 143. SIGHUP is not forwarded (R7).

### 5. Callers that dispatch from a thread, and who holds the handler today

| Caller | Thread that dispatches | Handler today | Covered by `87e56bc3`? | After |
|---|---|---|---|---|
| Runner batch, 2+ tasks (`lifecycle_runner.py:4867-4873`) | executor thread | none (the thread's install returns False; the runner installs nothing) | No; it introduced the main-thread-only return | `main()` scope plus thread registration |
| Runner batch, 1 task (`:4864-4865`) and main-thread `_dispatch_persona` via `self.dispatcher` | main | agy: per-dispatch handler on main. P5: none | agy yes; P5 no | both registered |
| Runner DAG (`:5001-5136`) | executor thread | none | No | `main()` scope plus thread registration |
| `dev_config dispatch` (`dev_config.py:2315-2464`) | main | per-dispatch | Yes; SIGHUP came with the epic | same semantics, now supervisor-based |
| `dispatch-wave` (`dev_config.py:2754-2814`) | each child's main thread; the parent's reaper threads only `communicate()` (`:2663-2669`) | children per-dispatch; parent `_forward_termination` | Yes | unchanged |
| Others | `run_external_review.py` has its own guard in its own process (`:1514-1551`, `:4599`); the runner calls it in-process only for `review_target_lock` (`lifecycle_runner.py:3590, 3724, 6549`); the `agy_quota.py` and `check_tasks.py` executors start no workers | none | n/a | untouched |

### 6. Regression tests

Add to `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`. All are new, each fails before the fix (reason given), uses no fixed sleep to synchronise, and kills every process group it starts in `finally`. Child interpreters are bounded and killed by `_run_child_with_deadline`.

**Helper changes:**

- Add `RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"` after `PROCESS_SAFETY_SCRIPT`.
- `_run_child_with_deadline`: add the keyword `signum: int = signal.SIGTERM` and send it with `proc.send_signal(signum)`. Update the docstring. Existing callers do not change.
- New helpers:

```python
def _tree_stub(path: Path, *, root_pid_file: Path, child_pid_file: Path) -> None:
    """Install a worker stub whose background child ignores SIGTERM, so teardown must escalate."""
    path.write_text(
        "#!/bin/sh\n"
        "cat > /dev/null\n"
        f"'{sys.executable}' -c 'import signal, time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)' &\n"
        f'echo $! > "{child_pid_file}"\n'
        f'echo $$ > "{root_pid_file}"\n'
        "wait\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _read_pids(*files: Path) -> list[int]:
    return [int(f.read_text().strip()) for f in files if f.is_file() and f.read_text().strip()]


def _running_pids(pids: list[int]) -> dict[int, str]:
    """Map each pid that still runs to its ps STAT; exited and zombie processes are left out."""
    running: dict[int, str] = {}
    for pid in pids:
        stat = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False
        ).stdout.strip()
        if stat and not stat.startswith("Z"):
            running[pid] = stat
    return running


def _kill_process_groups(pids: list[int]) -> None:
    """SIGKILL each pid's process group (stubs run in their own session), then the pid."""
    for pid in pids:
        for kill in (os.killpg, os.kill):
            try:
                kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def _dispatch_child_env(real_home: Path, bin_dir: Path) -> dict[str, str]:
    dropped = ("D3NEXUS_AGY_DIRECT_LOCK_HELD", "D3NEXUS_IDLE_TIMEOUT_SECONDS",
               "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB", "D3NEXUS_LOCK_DIR")
    env = {k: v for k, v in os.environ.items() if k not in dropped}
    env.update({
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "HOME": str(real_home), "REAL_HOME": str(real_home),
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "AGY_PROFILE": "p1",
    })
    return env


def _threaded_runner_script(
    repo: Path, real_home: Path, *, cli: str, args: list[str], prelude: str = ""
) -> str:
    """Child script: lifecycle_runner.main() whose runner dispatches one worker from a pool thread."""
    return f"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, {str(RUNNER_SCRIPTS_DIR)!r})
import lifecycle_runner
{prelude}

class PoolThreadRunner:
    def __init__(self, root, epic_slug, config):
        self.root = Path(root)

    def run(self, **_kwargs):
        dispatcher = lifecycle_runner.ModelDispatcher(
            self.root, timeout_seconds=600, idle_timeout_seconds=None,
            real_home=Path({str(real_home)!r}),
        )
        with ThreadPoolExecutor(max_workers=2) as pool:
            return pool.submit(dispatcher.dispatch, {cli!r}, {args!r}, "work").result()[0]


lifecycle_runner.LifecycleRunner = PoolThreadRunner
sys.exit(lifecycle_runner.main(["--epic", "demo", "--root", {str(repo)!r}]))
"""


def _signal_after_fork_prelude(cli: str, forked_pid_file: Path) -> str:
    """Child-script lines that raise SIGTERM in the spawning thread right after the first `cli` fork."""
    return f"""
import signal as _signal
import subprocess as _subprocess
from pathlib import Path as _Path


class _SignalRightAfterFork(_subprocess.Popen):
    fired = False

    def __init__(self, args, *rest, **kwargs):
        super().__init__(args, *rest, **kwargs)
        if (not _SignalRightAfterFork.fired and isinstance(args, list)
                and _Path(str(args[0])).name == {cli!r}):
            _SignalRightAfterFork.fired = True
            _Path({str(forked_pid_file)!r}).write_text(str(self.pid))
            _signal.raise_signal(_signal.SIGTERM)


_subprocess.Popen = _SignalRightAfterFork
"""
```

`signal.raise_signal` runs the Python handler before it returns on the main thread (checked on Python 3.15.2). From a pool thread it makes the main thread run the handler.

**Tests** (names are final; bodies as described):

1. `test_sigterm_on_the_runner_reaps_an_agy_worker_that_a_pool_thread_dispatched`
   - **Setup:** `_init_git_repo(repo)`; `_write_json(real_home/".d3nexus"/"agy_profiles.json", {"schema_version": 1, "pool": []})`; `_tree_stub(bin_dir/"agy", ...)`; script `_threaded_runner_script(repo, real_home, cli="agy", args=["--model", "gemini-4-hydrogen-xhigh"])`.
   - **Run:** `_run_child_with_deadline(..., env=_dispatch_child_env(...), sigterm_when=lambda: len(_read_pids(*pid_files)) == 2)`.
   - **Assert:** `_running_pids(_read_pids(*pid_files)) == {}`, sampled right after the runner is reaped; `returncode == -signal.SIGTERM`; `fcntl.flock(LOCK_EX | LOCK_NB)` succeeds on `real_home/.d3nexus/locks/agy-direct-p1.lock`.
   - **Before the fix:** the SIG_IGN child is still `S` after the runner died.
2. `test_sigterm_on_the_runner_reaps_a_claude_worker_that_a_pool_thread_dispatched`
   - **Setup:** as test 1 with a `claude` stub, `cli="claude"`, `args=["-p", "--model", "sonnet"]`, no pool file. This exercises `ModelDispatcher.dispatch`'s own spawn in `communicate()` on a pool thread.
   - **Assert:** no running pids; `returncode == -signal.SIGTERM`.
   - **Before the fix:** the tree survives.
3. `test_ctrl_c_on_a_main_thread_dispatch_reaps_the_worker_and_still_exits_as_an_interrupt`
   - **Setup:** empty pool and an `agy` stub. The child script first runs `signal.signal(signal.SIGINT, signal.default_int_handler)`, then calls `agy_dispatch.run_on_pool(persona_config.resolve_persona("programmer", repo, real_home=real_home), "write", prompt_file=..., cwd=repo, log=..., owner={...}, real_home=real_home, host_profile="p1")` on its main thread.
   - **Run:** `signum=signal.SIGINT`.
   - **Assert:** no running pids; `returncode == -signal.SIGINT`.
   - **Before the fix:** KeyboardInterrupt leaves the tree running.
4. `test_stop_signal_never_waits_for_an_attempt_log_lock_held_by_another_thread`
   - **Child script:** `proc = subprocess.Popen(["sleep", "30"], start_new_session=True)`. Stub `agy_dispatch._ps.terminate_process_tree` exactly as in the existing test at L1674-1680: `killpg` SIGKILL, then return `discovery_ok=False, used_pgid_fallback=True`. Inside `_open_attempt_log(...) as stream`, a daemon thread takes `stream._lock`, sets `held`, and waits on `release`. The main thread waits on `held`, then calls `installed, registration = _install_worker_sigterm_handler([proc], log_stream=stream, warnings_sink=[])`, then `try: signal.raise_signal(signal.SIGTERM) finally: release.set(); _restore_worker_signal_handlers(installed, registration)`.
   - **Assert:** `returncode == 143`; the log contains `process_tree_discovery_incomplete: fallback=True`.
   - **Before the fix:** the handler blocks on the lock, so the child misses the 20 s deadline and `pytest.fail` triggers.
5. `test_stop_signal_between_fork_and_registration_on_the_main_thread_still_reaps_the_worker`
   - **Setup:** a `claude` stub. Script: `_signal_after_fork_prelude("claude", forked_pid_file)` plus `agy_dispatch.run_on_pool(PersonaBinding(persona="programmer", alias="claude-sonnet", cli="claude", model_id="sonnet", effort="high", quota_pool="provider", fallback_alias=None, sources={"model": "cli", "effort": "cli"}), "write", ..., timeout_seconds=60.0)`, run on the child's main thread.
   - **Assert:** `_read_pids(forked_pid_file)` is non-empty; no running pids among the forked and child pids; `returncode == 143`.
   - **Cleanup:** `finally: _kill_process_groups(_read_pids(forked_pid_file, child_pid_file))`.
   - **Before the fix:** `SystemExit` raised inside `Popen.__init__` leaves the forked root alive.
6. `test_stop_signal_between_fork_and_registration_on_a_pool_thread_still_reaps_the_worker`
   - **Setup:** as test 2, with `prelude=_signal_after_fork_prelude("claude", forked_pid_file)`.
   - **Assert:** forked pid recorded; no running pids; `returncode == -signal.SIGTERM`.
   - **Before the fix:** `raise_signal` with `SIG_DFL` kills the runner at once and the root survives.
7. `test_error_in_the_supervision_loop_reaps_the_worker_before_the_host_lock_is_released`
   - **Setup:** in-process. `_disk_floor_workspace(tmp_path, monkeypatch)`, empty pool, `agy` stub on `PATH`, delete `D3NEXUS_AGY_DIRECT_LOCK_HELD` and `D3NEXUS_LOCK_DIR`.
   - **Monkeypatch** `dispatch._check_free_disk_gb` with a function that raises `RuntimeError("disk probe crashed")` once both pid files exist and otherwise returns `(True, 100.0)`. The preflight call passes.
   - **Monkeypatch** `dispatch.fcntl.flock` with a recorder that, on `LOCK_UN`, appends `((st_dev, st_ino) of os.fstat(fd), _running_pids(_read_pids(*pid_files)))` and then calls the saved real `fcntl.flock`.
   - **Run:** `pytest.raises(RuntimeError, match="disk probe crashed")` around `run_on_pool(..., host_profile="p1", min_free_disk_gb=1.0, disk_check_interval=0.05, timeout_seconds=60.0)`.
   - **Assert:** exactly one recorded unlock matches `os.stat(real_home/".d3nexus"/"locks"/"agy-direct-p1.lock")`, and its running map is `{}`.
   - **Cleanup:** `finally:` kill the process groups, then `os.waitpid(root, 0)` with `ChildProcessError` ignored.
   - **Before the fix:** the stub and its child are `S` at the host lock's unlock.
8. `test_supervisor_installs_nest_restore_once_and_leave_an_ignored_signal_ignored`
   - **Setup:** in-process, no signal sent. Save the SIGTERM and SIGHUP handlers; set SIGINT to `SIG_IGN` (restored in `finally`).
   - **Inside `with dispatch.supervise_worker_signals():`** SIGTERM is a new handler; SIGHUP is that same object; SIGINT stays `SIG_IGN`. A nested `_install_worker_sigterm_handler([None])` returns `installed is True` and leaves the SIGTERM handler identical. `_restore_worker_signal_handlers` leaves it in place.
   - **After the block:** SIGTERM and SIGHUP are back to their originals; SIGINT is still `SIG_IGN`.
   - **Before the fix:** `supervise_worker_signals` does not exist, and the old installer replaces `SIG_IGN`.

Test runtime is about 15 to 20 s in total. Each SIG_IGN tree costs the 1 s grace.

### 7. Places checked for round 3, at `f125cd1e`

- **`scripts/agy_dispatch.py`:**
  - `_AttemptLogStream` 303-373 (RLock 318; `write_chunk` 334-343 takes it); `_open_attempt_log` 376-394; pipe readers 851-876 (write the log from reader threads).
  - `_terminate_process_group` 574-605.
  - `_execute_launch` 898-1202: spawn 946-969; holder store 969; blocking wait 1008; poll loop 1045; teardown sites 1048, 1092, 1164, 1188; `finally` 1201-1202.
  - `_run_with_heartbeat` 1205-1228 (heartbeat thread takes the pool flock).
  - install and restore 1326-1371.
  - `_dispatch_direct_non_pool` 1374-1538 (install 1420, restore 1446).
  - `_run_leased_attempt` 1541-1832 (install 1619, restore 1650, lease release 1832).
  - `_dispatch_direct_agy_locked` 1887-2016 (marker 1912-1943 and 1992; flock 1963; unlock 2012-2016).
  - `_ledgered` 2019-2029; `run_on_pool` 2033-2379 (release 2305).
- **`scripts/_process_safety.py`:** `_is_pid_alive`, `_safe_signal_*` 154-183; `collect_descendant_tree_snapshot` 186-319 (one `subprocess.run(ps)`, no module lock); `terminate_process_tree` 328-467 (deadline 341-343).
- **`scripts/agy_profile_pool.py`:** `detect_host_profile` 151-163; leases flock (blocking `LOCK_EX`) 211-222; `_pid_alive` and `_is_lease_stale` 500-528; `_purge_stale_leases` 531-560; resident `pgrep` 811-814; purge on acquire 1026-1040; `heartbeat` 1937; `release` 1965-1990.
- **`scripts/persona_config.py`:** `resolve_persona_lock_dir` 279-285 (`D3NEXUS_LOCK_DIR` override).
- **`scripts/dev_config.py`:** `_load_module_by_path` 34-60 and 67; `cmd_dispatch` 2315-2386 (write lock released in `finally` 2384-2386); `_acquire_cwd_write_lock` 2389-2407; `_run_dispatch` 2410-2464; wave spawn, reap, `_forward_termination`, `_run_wave_children` 2605-2723; CLI 3386 and 3403.
- **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`:**
  - imports 40-51; `_load_kit_module` and `_agy_dispatch` 292-339; `ModelDispatcher` 983-1031;
  - `_dispatch_via_pool` 1134-1212; `_terminate_pgid_safely` 1214-1235; `dispatch` 1266-1463;
  - `_cleanup_armed_on_exception` 1810-1835; `_dispatch_persona` 2061-2150; post-dispatch failure 3300-3336;
  - prompt 4138; `_make_slot_dispatcher` 4782-4789; batch 4864-4900; DAG 5001-5160; pool size 5377;
  - `run_full_auto_queue` `except BaseException` 8755-8780; `main` 8782-8951.
- **`skills/dev-implementation/resources/scripts/run_external_review.py`:** module load 219-227; own guard 1514-1551; SIGTERM 4599-4600; the runner's in-process use 3590, 3724, 6549 (`review_target_lock` only).
- **`scripts/safe_command_runner.py`** 860-956: own handler, never in the runner's process.
- **Standard library (Python 3.15.2):** `Popen.poll` uses `_waitpid_lock.acquire(False)`; `subprocess.run` kills its child on any exception. Probed: `raise_signal` handles the signal synchronously; a handler that runs `ps` and re-sends SIGTERM while another thread waits on its own Popen exits `-15` without deadlock; chaining to `default_int_handler` exits `-2`.

### 8. Existing tests that pin the touched behaviour

All keep passing. No test file that existed before the epic is edited.

- **`tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`** (the epic's file):
  - 1187-1200: install and restore of SIGTERM and SIGHUP. This assumes SIGHUP is not ignored in the pytest process.
  - 1542-1653: pooled SIGTERM on the main thread: 143, worker gone, lease freed (the `SystemExit` path).
  - 1656-1703: SIGTERM while the main thread holds the log lock: 143 plus the warning. The warning is now written by `os.write`.
  - 888-1200 FR-03 (c): the stub keyword set `grace_seconds`, `root_command` is kept.
  - 340-516 EC-03 and 517-705 ST-03: threaded `run_on_pool` without a handler; the lock still serialises.
  - Direct `_execute_launch(..., active_proc_holder=...)` calls at 459, 495, 1280, 1960 and 2165 (now registered `auto`).
- **`tests/test_pwd_dispatch_wave.py`:** 1089-1094 (child `dispatch` SIGTERM → `128 + 15`); 572-584 and 894-915 (`_forward_termination`, untouched).
- **`tests/test_lifecycle_runner.py`:** 289-318 (ALR-HP-02: Popen called once with `start_new_session`; the lambda calls it once); 345-376 (ALR-AR-01: two-value `poll` side effect, which the supervisor never calls; `killpg(12345, SIGTERM)` with an int pid).
- **`tests/test_erif_runner_isolation_and_preflight_integration.py`:** 1278-1520 (ERIF-AR-02; `rer._terminate_process_group` belongs to `run_external_review`, unchanged); `_execute_launch` holders at 1996 and 2006.
- **`tests/test_lfwh_runner_worktree_and_release_integration.py`:** `_execute_launch` holders at 1161 and 1185.
- **`tests/test_fpg_agy_dispatch.py`**, **`tests/test_fpg_runner_personas.py`**, **`tests/test_lte_headless_flags.py`:** `run_on_pool` and `_dispatch_via_pool` result mapping, unchanged.
- **`tests/test_rsdh_heartbeat_quality.py:775`:** the `_terminate_process_group` there belongs to `verify_polyglot_registry`. Not touched.

### 9. Scoped verification

Run alone on a quiet host: no `-n`, and not beside `scripts/verify.sh` or any other heavy job. Four of these files have short deadlines on live process trees:

- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`: 20 s signal deadlines, 0.8 s idle timeouts;
- `tests/test_pwd_dispatch_wave.py`;
- `tests/test_erif_runner_isolation_and_preflight_integration.py`;
- `tests/test_lfwh_runner_worktree_and_release_integration.py`.

```bash
python3 -m pytest -q --tb=short -p no:cacheprovider \
  tests/test_dspf_dispatch_supervision_and_telemetry_integration.py \
  tests/test_pwd_dispatch_wave.py \
  tests/test_erif_runner_isolation_and_preflight_integration.py \
  tests/test_lfwh_runner_worktree_and_release_integration.py \
  tests/test_fpg_agy_dispatch.py \
  tests/test_lifecycle_runner.py \
  tests/test_fpg_runner_personas.py \
  tests/test_lte_headless_flags.py
ruff check scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  tests/test_dspf_dispatch_supervision_and_telemetry_integration.py
ruff format --check tests/test_dspf_dispatch_supervision_and_telemetry_integration.py
mypy scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  tests/test_dspf_dispatch_supervision_and_telemetry_integration.py \
  --ignore-missing-imports --follow-imports=silent
```

**RED check:** run the 8 new tests at `f125cd1e` before applying any edit; each must fail for the reason given in section 6.

### 10. Residual risks

- **R1. SIGKILL of the supervisor cannot be handled.** On a later run:
  - the pool purges the dead-PID lease on the next acquire (`agy_profile_pool.py:514-528`, `:1026-1040`) and skips the profile as `resident_process` only if `pgrep -f antigravity_homes/<p>/` (`:811-814`) matches the orphan;
  - the direct host lock is free at once, and nothing detects the orphan;
  - the slot stays `working`, and the other planner's resume guard must refuse to reset its dirty or unmerged work.

  No new mechanism is built for this.
- **R2. A slow pool-thread spawn.** If a pool thread's `Popen()` has not returned 2.0 s after the stop, the handler stops waiting, and the re-sent signal can end the process before that thread reaps its late tree. Reason: a bounded shutdown.
- **R3. Double-forks between polls.** A descendant that double-forks into a new session between two 50 ms polls without sharing a captured PID or PGID escapes. This is the HLD LCD-1 boundary and is unchanged.
- **R4. Descendants of a root that exited on its own** (success, non-zero exit) are not reaped. Once the root is reaped its PID and PGID may be reused, so signalling them is unsafe. Unchanged.
- **R5. PID reuse window.** The handler checks `returncode is None` and then signals by PID; a pool thread may reap the root in between (microseconds). Same exposure as the existing timeout teardown; not practical.
- **R6. First Ctrl-C between two dispatches.** On a threaded runner with no worker registered at that instant, the first Ctrl-C behaves as today: a pool thread may still start its next dispatch, and the runner waits for it. The next Ctrl-C reaps it. Reason: this keeps `input()` prompts (`lifecycle_runner.py:4138`) catching Ctrl-C and continuing.
- **R7. `dispatch-wave` parent and SIGHUP.** The parent forwards SIGINT and SIGTERM but not SIGHUP (`dev_config.py:2673-2695`, outside this plan's files). A hangup ends the parent; the children (own sessions) finish their workers, release their own locks normally, and lose their JSON results. No ownership is released early.
- **R8. P5 output on SIGTERM or SIGHUP.** The runner keeps a claude or codex worker's output in memory and writes the task log only after return, so process death loses it, as today. Only `agy_dispatch` streams an attempt log.
- **R9. Callers without the supervisor.** A library caller that dispatches off the main thread without opening `supervise_worker_signals()` gets no handler, as today. The only production caller of that kind, the runner, now opens it in `main()`.
- **R10. A re-sent signal skips atexit and stdio flushing**, as the default action does today.
- **R11. `nohup pytest`.** The existing (e) block and test 8 assume SIGHUP is not ignored in the pytest process; under `nohup pytest`, (e) would fail. `scripts/verify.sh` has no `nohup` or `trap`.
- **Decision for Role 1.0:** keeping an inherited `SIG_IGN` for SIGTERM and SIGHUP is this plan's reading of task_03 `:131` (see section 3). It is not a halt criterion.

## Part B: findings 2 and 3

### Fix plan: cross-model review round 2, findings 2 and 3

#### Files and functions this plan edits

Another planner owns finding 1 (`scripts/agy_dispatch.py`, plus the process entry point and signal functions of `lifecycle_runner.py`). This plan touches none of them.

- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
  - new `_is_own_worktree`
  - `_slot_has_dirty_or_unmerged_work`
  - `_preserved_slot_block_reason`
  - `init_slots` (one call site)
  - `sync_slot` (signature, guard call, reset block, slot entry)
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
  - new module items: `TEARDOWN_DRAIN_SECONDS`, `_exception_detail`, `_decode_stream`, `_append_line`, class `_DispatchSupervisor`, dataclass `_SlotOutcome`
  - `ModelDispatcher`: `__init__`, `dispatch`, new `_supervise_direct`, new `_drain_after_teardown`, new `_with_cancel_note`
  - `LifecycleRunner`: `__init__`, `save_state`, `_record_task_failure_error`, `_find_preserved_failed_slot`, `_init_pool_slots`, `_make_slot_dispatcher`, new `_sync_slot_for_task`, new `_run_task_in_slot`, new `_settle_slot_outcome`, `_run_pool_batch`, `_run_dag_ready_queue_pool`, `step_implementation` (sequential branch only)
  - Not touched: `main`, `run_full_auto_queue`, any signal function.
- `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`: add four imports; append helpers and eight tests.
- `tests/test_dspf_pool_slug_and_observations_integration.py`: append three tests.
- No other production file is needed. No test file that existed before the epic is edited.

#### Context

Round 2 reviewed `a57ac23b` (code identical at `f125cd1e`).

- **Finding 2.** A worker that raises leaves every slot of its batch `working`. A resume then resets those slots, so dirty work and unmerged commits are lost.
- **Finding 3.** A timed-out direct dispatch on the `communicate` path drops everything both streams carried.

Round 1 already listed the root of finding 2 as residual 2 ("If `_execute_single_task` raises inside a worker thread, the slots stay `working`"). It also listed residual 1 (batch successes after a failed slot are not merged) and residual 5 (a reset in a slot directory that is not a worktree acts on the main checkout). All three are the same class: a `working` status that nobody can trust after its writer stopped. This plan closes the class instead of adding a third narrow patch.

#### Verdicts

##### Finding 2: Valid

What happens in the code at `f125cd1e`:

- **Batch scheduler.** `lifecycle_runner.py:4872-4873` calls `future.result()` in slot order. A worker exception propagates at once. The `with ThreadPoolExecutor` exit still waits for the other workers, but none of their outcomes is recorded: the failed-slot marking at `:4877-4896` and the merges at `:4900-4951` never run.
- **DAG scheduler.** It has the same defect at `:5136` (`_, _, ok = fut.result()`).
- **Single-task batch.** It runs `run_in_slot` on the main thread (`:4864-4865`), and an exception escapes the same way.
- **How a resume loses the work.**
  1. Every affected slot keeps `status: "working"`, written at wave start (`:4822-4831`, `:5070-5079`).
  2. `_find_preserved_failed_slot` skips `working` entries (`:4688-4692`), and so does `manage_worker_pool._preserved_slot_block_reason` (`manage_worker_pool.py:1255`, with `RESETTABLE_SLOT_STATUSES` at `:67`).
  3. `init_slots` then rewrites the entry to `idle` (`:1119-1137`).
  4. The first wave's `sync_slot(status="working")` passes the guard and runs `git reset --hard` and `git clean -fd` (`:1327-1348`).
- **Probe.** The reviewer's probe in the raw log (`slot_status_updates [(1, 'working'), (2, 'working')]`, `dirty_working_slot_reset_guard None`) matches this.
- **Same defect after Ctrl-C.** On the main thread, Ctrl-C raises `KeyboardInterrupt` at `future.result()` or `wait_futures()`. The executor exit then waits for each worker to finish on its own (children run in their own session, so they never see SIGINT), and the slots end up unrecorded in the same way.
- **Governing text:**
  - HLD `dispatch_supervision_pool_and_full_auto_safety.md:50` ("guard dirty `status="failed"` slots against destructive `sync` resets") and `:168` ("emit `status="failed"` (`reset_worktree=False`) on task failure").
  - BDD DSPF-FR-05 (`bdd_scenarios.md:160-164`): the slot's work "remains intact on disk across both CLI sync and runner resume".
  - Task 05 Decision `task_05_...md:134` and Task 04 Decision `task_04_...md:118`.
- **Origin.** The unprotected `future.result()` already exists at the merge base (`main`, `lifecycle_runner.py:4493`, `:4726`). The guard that trusts `working` came with this epic (`manage_worker_pool.py:1239-1265`), and round 1 left the gap as residual 2.
- **What a user sees today.**
  - A worker thread raises (a helper's `SystemExit`, an `OSError`, or the `save_state` tmp-file race at `:2249-2264` against a worker's `_halt_with_decision` at `:1894`). The user gets a traceback. The sibling's finished task is not merged, and the heartbeat shows both slots `working`.
  - On `--resume`, the first wave hard-resets both slots. The failed task's edits and the sibling's committed but unmerged work are discarded without a `SLOT_PRESERVED_FAILED` halt.
  - Ctrl-C during a parallel wave makes the runner seem to hang for up to `timeout_seconds` (1800 s by default), and then the same loss follows on resume.

##### Finding 3: Valid

What happens in the code at `f125cd1e`:

- **The reported path.** `lifecycle_runner.py:1348-1359` catches `subprocess.TimeoutExpired` from `proc.communicate(...)`, tears the tree down, and returns `124, "", timeout_err`. The log written there has an empty STDOUT and only the timeout line.
- **Bytes, not text.** CPython's `TimeoutExpired.output` and `.stderr` hold the bytes read so far, even in text mode. A second `communicate()` returns everything as text. I confirmed both with a standalone probe on Python 3.15.2:
  - first timeout: `bytes`, 1 048 591 bytes;
  - second `communicate(timeout=2)` after the kill: `str`, with the partial lines, the lines written in the SIGTERM handler, and all 1 048 576 `x`.
- **Escaped grandchild.** A grandchild that escaped the reaper and holds the pipes makes the second call time out at 2.00 s. That `TimeoutExpired` carries the bytes read so far.
- **Sibling defects in the same supervisor:**
  - `except Exception` at `:1360-1370` (communicate path) and `:1453-1463` (streaming path) returns without reaping. The CLI and its children keep running, and the output is dropped.
  - `KeyboardInterrupt` and `SystemExit` raised on the main thread (sequential path, single-task batch) leave both paths without reaping. The children run in their own session (`start_new_session=True`, `:1302`), so SIGINT never reaches them.
- **Governing text:** HLD `:51` and `:168` ("persisting `ctx["log_path"]` and delegating `_terminate_pgid_safely` ... on non-`agy` branches"), BDD DSPF-ST-05 (`bdd_scenarios.md:100-103`: the log holds "stdout/stderr and exit metadata"), and Task 05 Decision `:132`.
- **Origin.** The merge base already returns an empty stdout on timeout (`main`, `lifecycle_runner.py:1268-1274`). This epic added the log write that now records the loss as the persisted diagnostic.
- **What a user sees today.**
  - With `--idle-timeout 0` (or `idle_timeout_seconds: null`), a claude, codex or kiro task that hits the hard limit leaves `.devtool/logs/tasks/<task>.pool.log` and `<task>.log` with an empty STDOUT and no CLI stderr, so the cause of the hang is invisible.
  - Any exception, or Ctrl-C, during a direct dispatch leaves the CLI running in its own session.

#### Root-cause rules (close the class)

1. **A scheduler records every worker before it returns or re-raises.**
   - One routine, `_settle_slot_outcome`, records each outcome for both schedulers: a success merges, and anything else marks the slot `failed` with `reset_worktree=False`.
   - Workers cannot raise past it: `_run_task_in_slot` turns any `BaseException` into the outcome.
   - The original exception is re-raised after settlement. If an interrupt arrives on the scheduler thread, the scheduler first stops the live dispatches (rule 3), then awaits and settles them.
2. **A status is trusted only while its writer can still act on it.**
   - A `working` or `review` entry written by a lifecycle runner carries `runner_pid`. A runner can die mid-task, so every reset gate judges such a slot by its real git state, like a failed slot or one with no readable entry:
     - dirty files outside the materialized cache mounts;
     - commits not in the target ref;
     - for a directory that is not its own git worktree: anything that is not a metadata-only ghost.
   - A clean slot is reused with no manual step.
   - One predicate, `_preserved_slot_block_reason`, serves the runner pre-check, `init_slots` and `sync_slot`; the runner's private copy goes.
   - An entry without `runner_pid` (manual orchestrator flow) keeps today's rule. Two pre-epic tests pin that rule, so it cannot change.
3. **Every early exit of a direct dispatch reaps the tree and keeps the output.**
   - "Early exit" means a hard limit, an idle limit, an exception, `KeyboardInterrupt` or `SystemExit`. The output read so far goes into the result and the log.
   - The drain after the kill is bounded: `TEARDOWN_DRAIN_SECONDS` on the communicate path, 1 s per reader thread on the streaming path.
   - A per-runner `_DispatchSupervisor` tracks live direct dispatches, so a stopping scheduler can reap them. It also refuses any new dispatch after a stop.
4. **A reset never runs git in a slot directory that is not its own worktree.** Git would act on the enclosing checkout. This closes round 1 residual 5 for one `git rev-parse` per reset.

#### Edits: `skills/dev-implementation/resources/scripts/manage_worker_pool.py`

Line numbers are at `f125cd1e`.

**P1. Add a helper directly above `_slot_has_dirty_or_unmerged_work` (`:1223`).**
```python
def _is_own_worktree(slot_path: Path) -> bool:
    """True when git resolves `slot_path` to its own checkout, not to an enclosing repository."""
    top = _ws._git_stdout(slot_path, "rev-parse", "--show-toplevel")
    if not top:
        return False
    try:
        return os.path.samefile(top, slot_path)
    except OSError:
        return False
```

**P2. Replace `_slot_has_dirty_or_unmerged_work` (`:1223-1236`).**
```python
def _slot_has_dirty_or_unmerged_work(
    slot_path: Path, target_ref: str, *, main_wt: Path | None = None
) -> bool:
    """True unless `slot_path` is its own clean worktree with no commits outside `target_ref`.

    Materialized cache mounts are not work. A directory git does not resolve as its own
    worktree holds work unless it is a metadata-only ghost, because git would answer for
    the enclosing checkout.
    """
    if not _is_own_worktree(slot_path):
        return _ws.ghost_reason(slot_path) is None
    if not _slot_tree_is_clean(main_wt if main_wt is not None else slot_path, slot_path):
        return True
    if _ref_exists(slot_path, target_ref) and _ref_exists(slot_path, "HEAD"):
        if not _is_ancestor(slot_path, "HEAD", target_ref):
            return True
    return False
```
`_slot_tree_is_clean` (`:2388-2409`) already skips `??` entries for materialized mounts. A symlink mount such as `node_modules` shows as `?? node_modules` even when `.gitignore` has `node_modules/`; the probe confirmed it.

**P3. Replace `_preserved_slot_block_reason` (`:1239-1265`).**
```python
def _preserved_slot_block_reason(
    entry: Any, slot_path: Path, target_ref: str, *, main_wt: Path | None = None
) -> str | None:
    """Return why resetting `slot_path` would destroy work, or None when the reset is safe.

    A resettable status without `preserved_failed` is trusted, except a `working` or `review`
    status stamped with `runner_pid`: that runner may have died mid-task, so the slot is then
    judged by its real git state, like a failed slot or one whose entry is missing, unreadable
    or invalid. A metadata-only ghost directory holds no work.
    """
    if not slot_path.is_dir():
        return None
    status = ""
    preserved = False
    runner_pid: Any = None
    if isinstance(entry, Mapping):
        status = str(entry.get("status") or "").strip().lower()
        preserved = bool(entry.get("preserved_failed", False))
        if status in ACTIVE_SLOT_STATUSES:
            runner_pid = entry.get("runner_pid")
        if status in RESETTABLE_SLOT_STATUSES and not preserved and runner_pid is None:
            return None
    if status == "failed" or preserved:
        reason = "holds preserved failed work"
    elif runner_pid is not None:
        reason = (
            f"was left {status!r} by lifecycle runner pid {runner_pid} and holds "
            "uncommitted or unmerged work"
        )
    elif _ws.ghost_reason(slot_path) is not None:
        return None
    else:
        reason = "has no readable heartbeat state and holds work"
    if not _slot_has_dirty_or_unmerged_work(slot_path, target_ref, main_wt=main_wt):
        return None
    return reason
```

**P4. `init_slots` (`:1062-1066`).** Pass `main_wt=main_wt` as a fourth argument to `_preserved_slot_block_reason`.

**P5. `sync_slot`.**
- Signature (`:1281`): after `force_reset: bool = False,` add `runner_pid: int | None = None,`. The CLI does not expose it.
- Guard call (`:1316-1320`): add `main_wt=main_wt` to the `_preserved_slot_block_reason` call.
- Reset block: make the check below the first statement inside `if normalized_status in ("working", "idle") and reset_worktree:` (`:1327`), before `target_ref = ...`. It runs even with `force_reset`.
```python
        if not _is_own_worktree(slot_path):
            raise PoolError(
                f"SLOT_NOT_A_WORKTREE: {slot_path} is not a git worktree of its own, so a "
                "reset there would act on the enclosing checkout; move its files out, delete "
                "the directory, then run `init`",
                code="SLOT_NOT_A_WORKTREE",
            )
```
- Slot entry: directly after the `slot_entry: dict[str, Any] = {...}` literal (`:1557-1563`), add:
```python
        if runner_pid is not None and normalized_status in ACTIVE_SLOT_STATUSES:
            # A runner can die mid-task; later resets must then check the slot's git state.
            slot_entry["runner_pid"] = int(runner_pid)
```
- `_emit_pool_heartbeat` replaces whole entries. Any later write (`failed`, merge `idle`, init) therefore drops `runner_pid`, which is the intent.

#### Edits: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`

**R1. Constant.** After `REVIEW_MIN_IDLE_TIMEOUT_SECONDS` (`:53`):
```python
# Longest wait for output still buffered after a dispatch's process tree was torn down.
TEARDOWN_DRAIN_SECONDS: float = 2.0
```

**R2. Module helpers.** Directly above `class ModelDispatcher` (`:983`):
```python
def _exception_detail(exc: BaseException) -> str:
    """`Type: message`, or the bare type name when the message is empty."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _decode_stream(value: str | bytes | None) -> str:
    """Captured output as text; `TimeoutExpired` carries bytes even for a text-mode process."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _append_line(text: str, line: str) -> str:
    """`text` with `line` appended on its own line."""
    return f"{text.rstrip()}\n{line}" if text.strip() else line
```

**R3. `ModelDispatcher.__init__` (`:986-1005`).**
- After `pool_dispatcher: Any = None,` add `supervisor: _DispatchSupervisor | None = None,`.
- After `self.real_home = real_home` add `self.supervisor = supervisor`.

**R4. New methods directly after `_terminate_pgid_safely` (`:1235`).**
```python
    @staticmethod
    def _drain_after_teardown(
        proc: subprocess.Popen[str],
        first_timeout: subprocess.TimeoutExpired | None,
    ) -> tuple[str, str]:
        """Return what the torn-down tree wrote to both pipes, waiting at most `TEARDOWN_DRAIN_SECONDS`.

        `communicate()` keeps what it already read, so this returns everything from the start. A
        descendant that escaped the reaper can hold the pipes open; the second timeout then yields
        the output read so far and the pipes are closed.
        """
        try:
            out, err = proc.communicate(timeout=TEARDOWN_DRAIN_SECONDS)
        except subprocess.TimeoutExpired as exc:
            out, err = exc.output, exc.stderr
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    with contextlib.suppress(OSError, ValueError):
                        pipe.close()
        except (OSError, ValueError):
            out, err = (
                (first_timeout.output, first_timeout.stderr)
                if first_timeout is not None
                else (None, None)
            )
        return _decode_stream(out), _decode_stream(err)

    def _with_cancel_note(self, returncode: int, stderr: str) -> str:
        """Name the runner stop that ended this process, so the task error says why."""
        reason = self.supervisor.stop_reason if self.supervisor is not None else None
        if returncode == 0 or reason is None:
            return stderr
        return _append_line(stderr, f"dispatch cancelled: runner stopping ({reason})")
```

**R5. `dispatch` (`:1266-1463`). Split it into routing plus a new `_supervise_direct`.**

Changes inside `dispatch`:
1. After `self.last_dispatch_result = None` (`:1269`) insert:
```python
        stop_reason = self.supervisor.stop_reason if self.supervisor is not None else None
        if stop_reason is not None:
            return 130, "", f"dispatch cancelled: runner stopping ({stop_reason})"
```
2. Keep `:1271-1325` unchanged: the agy routing, `direct_log_path`, `cmd`, `launch_env`, `Popen` and both spawn-failure branches.
3. Replace `:1327-1463` (from `is_mock_proc = ...` to the end of `dispatch`) with:
```python
        if self.supervisor is not None and not self.supervisor.register(proc):
            # The runner began stopping between the check above and the spawn.
            with contextlib.suppress(Exception):
                self._terminate_pgid_safely(proc)
            cancel_err = f"dispatch cancelled: runner stopping ({self.supervisor.stop_reason})"
            self._write_direct_dispatch_log(
                direct_log_path, cli=cli, cmd=cmd, returncode=130, stdout="", stderr=cancel_err
            )
            return 130, "", cancel_err
        try:
            return self._supervise_direct(
                proc, cli=cli, cmd=cmd, prompt=prompt, direct_log_path=direct_log_path
            )
        finally:
            if self.supervisor is not None:
                self.supervisor.unregister(proc)
```

New method directly after `dispatch`. It is the old `:1327-1463` body moved; the new or changed lines are marked `# NEW` and must not keep that marker comment.
```python
    def _supervise_direct(
        self,
        proc: subprocess.Popen[str],
        *,
        cli: str,
        cmd: Sequence[str],
        prompt: str,
        direct_log_path: Path | None,
    ) -> tuple[int, str, str]:
        """Wait for a direct dispatch under its hard and idle limits.

        Every early exit (a limit, an error, Ctrl-C or SystemExit) reaps the process tree and
        keeps the output read so far, in the result and in the log, before it returns or re-raises.
        """
        is_mock_proc = type(proc).__module__.startswith("unittest.mock")
        eff_idle = (
            float(self.idle_timeout_seconds)
            if self.idle_timeout_seconds is not None and self.idle_timeout_seconds > 0
            else None
        )
        if is_mock_proc or eff_idle is None:
            try:
                stdout, stderr = proc.communicate(
                    input=prompt, timeout=self.timeout_seconds
                )
            except subprocess.TimeoutExpired as exc:
                self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, exc)  # NEW
                err = _append_line(  # NEW
                    err,
                    f"Process timeout: execution timed out after {self.timeout_seconds}s",
                )
                self._write_direct_dispatch_log(
                    direct_log_path, cli=cli, cmd=cmd, returncode=124, stdout=out, stderr=err
                )
                return 124, out, err
            except BaseException as exc:  # NEW: was `except Exception`, which did not reap
                with contextlib.suppress(Exception):
                    self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, None)
                err = _append_line(err, f"Process execution error: {_exception_detail(exc)}")
                self._write_direct_dispatch_log(
                    direct_log_path, cli=cli, cmd=cmd, returncode=1, stdout=out, stderr=err
                )
                if not isinstance(exc, Exception):
                    raise
                return 1, out, err
            rc = int(proc.returncode or 0)
            stdout = stdout or ""  # NEW
            stderr = self._with_cancel_note(rc, stderr or "")  # NEW
            self._write_direct_dispatch_log(
                direct_log_path, cli=cli, cmd=cmd, returncode=rc, stdout=stdout, stderr=stderr
            )
            return rc, stdout, stderr

        out_chunks: list[str] = []  # NEW: moved out of the try
        err_chunks: list[str] = []  # NEW: moved out of the try
        readers: list[threading.Thread] = []  # NEW
        try:
            # unchanged: the stdin write block, `last_activity`, and `_drain` (old :1373-1394)
            t_out = threading.Thread(
                target=_drain, args=(proc.stdout, out_chunks), daemon=True
            )
            t_err = threading.Thread(
                target=_drain, args=(proc.stderr, err_chunks), daemon=True
            )
            t_out.start()
            readers.append(t_out)  # NEW
            t_err.start()
            readers.append(t_err)  # NEW
            # unchanged: the poll loop and the `if timed_out_reason is not None:` block (old :1405-1437)
            t_out.join(timeout=2.0)
            t_err.join(timeout=2.0)
            final_rc = int(proc.returncode or 0)
            final_out = "".join(out_chunks)
            final_err = self._with_cancel_note(final_rc, "".join(err_chunks))  # NEW
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=final_rc,
                stdout=final_out,
                stderr=final_err,
            )
            return final_rc, final_out, final_err
        except BaseException as exc:  # NEW: was `except Exception`, which did not reap
            with contextlib.suppress(Exception):
                self._terminate_pgid_safely(proc)
            for reader in readers:
                reader.join(timeout=1.0)
            partial_out = "".join(out_chunks)
            partial_err = _append_line(
                "".join(err_chunks), f"Process execution error: {_exception_detail(exc)}"
            )
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout=partial_out,
                stderr=partial_err,
            )
            if not isinstance(exc, Exception):
                raise
            return 1, partial_out, partial_err
```
Remove the two old `out_chunks`/`err_chunks` declarations inside the try (old `:1380-1381`). The stdin block, `_drain`, the poll loop and the timeout block stay byte-identical.

**R6. New classes.** Directly above `class LifecycleRunner` (`:1466`):
```python
class _DispatchSupervisor:
    """Live direct dispatches of one runner, so a stopping scheduler can end them.

    `stop()` refuses every later dispatch and reaps the process trees running now, plus pooled
    `agy` workers through `agy_dispatch.terminate_active_workers` when that exists.
    """

    def __init__(self) -> None:
        # Re-entrant: a signal handler on the main thread may call stop() inside register().
        self._lock = threading.RLock()
        self._procs: set[subprocess.Popen[str]] = set()
        self.stop_reason: str | None = None

    def register(self, proc: subprocess.Popen[str]) -> bool:
        """Track `proc`; return False once stopping, so the caller reaps it at once."""
        with self._lock:
            if self.stop_reason is not None:
                return False
            self._procs.add(proc)
            return True

    def unregister(self, proc: subprocess.Popen[str]) -> None:
        with self._lock:
            self._procs.discard(proc)

    def stop(self, reason: str) -> None:
        """Refuse new dispatches and reap every live one; later calls only reap again."""
        with self._lock:
            if self.stop_reason is None:
                self.stop_reason = reason or "stop"
            live = list(self._procs)
        for proc in live:
            with contextlib.suppress(Exception):
                ModelDispatcher._terminate_pgid_safely(proc)
        with contextlib.suppress(Exception):
            terminate_agy = getattr(_agy_dispatch(), "terminate_active_workers", None)
            if callable(terminate_agy):
                terminate_agy()


@dataclass(frozen=True)
class _SlotOutcome:
    """How one pool worker ended; `error` is re-raised after every slot is recorded."""

    slot_idx: int
    task_slug: str
    ok: bool
    error: BaseException | None = None
```

**R7. `LifecycleRunner.__init__` (`:1469-1495`).**
- Before `self.dispatcher = ModelDispatcher(` insert `self._dispatch_supervisor = _DispatchSupervisor()`.
- Add `supervisor=self._dispatch_supervisor,` as the last argument of that `ModelDispatcher(...)` call.
- After `self._checkpoint_lock = threading.Lock()` add `self._state_file_lock = threading.Lock()`.

**R8. `save_state` (`:2249-2264`).** Keep `path`, the `mkdir` and `tmp_path` as they are. Wrap the rest (`data_str` through `tmp_path.replace(path)`) in:
```python
        # Worker threads and the scheduler thread both save; one shared tmp file allows one writer.
        with self._state_file_lock:
            ...
```
Today a worker's `_halt_with_decision` (`:1894`) and the scheduler's settlement can both open `<state>.tmp`. The second `replace` then raises `FileNotFoundError` on the scheduler thread, an exception settlement must not cause.

**R9. `_record_task_failure_error` (`:4638-4653`).** Change the signature to `(self, task_slug: str, slot_path: Path | None = None, *, detail: str | None = None) -> None`. Insert directly after `prior = (self.state.last_error or "").strip()`:
```python
        if detail and detail not in prior:
            prior = f"{prior}; {detail}" if prior else detail
```

**R10. Delegate the preservation pre-check to the pool predicate.**

Replace `_find_preserved_failed_slot` (`:4655-4722`) with:
```python
    def _find_preserved_failed_slot(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_branch: str,
        pool_size: int,
        epic_wt: Path | None = None,
    ) -> tuple[int, Path, str | None, str | None] | None:
        """Return `(slot_idx, slot_path, task_id, state_note)` for a slot `init_slots` must not reset.

        `manage_worker_pool._preserved_slot_block_reason` decides, so this check and the pool's own
        gates cannot drift apart. An unreadable heartbeat counts as a missing entry.
        """
        slots_reader = getattr(pool_mod, "_active_tasks_from_heartbeat", None)
        block_reason = getattr(pool_mod, "_preserved_slot_block_reason", None)
        if not callable(slots_reader) or not callable(block_reason):
            return None
        read_note: str | None = None
        try:
            existing_slots: Any = slots_reader(repo_root, self.epic_slug)
        except Exception as exc:
            existing_slots = {}
            read_note = f"heartbeat unreadable: {exc}"
        if not isinstance(existing_slots, Mapping):
            existing_slots = {}
        for slot_idx in range(1, pool_size + 1):
            raw_entry = existing_slots.get(f"slot-{slot_idx}") or existing_slots.get(
                str(slot_idx)
            )
            entry = raw_entry if isinstance(raw_entry, Mapping) else None
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            if not slot_path.is_dir():
                continue
            reason = block_reason(entry, slot_path, epic_branch, main_wt=epic_wt)
            if not isinstance(reason, str) or not reason:
                continue
            raw_tid = entry.get("task_id") if entry is not None else None
            tid = str(raw_tid).strip() if raw_tid else None
            note = f"{read_note}; {reason}" if read_note else reason
            return slot_idx, slot_path, tid, note
        return None
```
In `_init_pool_slots` (`:4755-4757`), pass `epic_wt` as the fifth argument. The `isinstance(reason, str)` check keeps the `MagicMock` pool used by `test_phase3_watchdog_se12_and_c7.py` from reading as "blocked".

**R11. `_make_slot_dispatcher` (`:4789-4795`).** Add `supervisor=self._dispatch_supervisor,` to the `ModelDispatcher(...)` call.

**R12. New methods directly before `_run_pool_batch` (`:4810`).**
```python
    def _sync_slot_for_task(
        self,
        pool_mod: Any,
        repo_root: Path,
        slot_idx: int,
        base_ref: str,
        task_id: str,
        wave: int | None,
    ) -> bool:
        """Reset a slot for `task_id` and stamp it with this runner's pid.

        The pid marks the `working` status as one whose writer can die mid-task, so a later
        reset or `init` judges the slot by its real git state instead of trusting the status.
        """
        kwargs: dict[str, Any] = {
            "slot": slot_idx,
            "base_ref": base_ref,
            "task_id": task_id,
            "active_wave": wave,
            "status": "working",
        }
        try:
            sig = inspect.signature(pool_mod.sync_slot)
            accepts_pid = "runner_pid" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
        except (TypeError, ValueError):
            accepts_pid = False
        if accepts_pid:
            kwargs["runner_pid"] = os.getpid()
        return pool_mod.sync_slot(repo_root, self.epic_slug, self.epic_slug, **kwargs)

    def _run_task_in_slot(
        self,
        pool_mod: Any,
        repo_root: Path,
        slot_idx: int,
        task_slug: str,
        wave: int | None,
    ) -> _SlotOutcome:
        """Run one task in its pool slot; any exception, even KeyboardInterrupt or SystemExit, becomes the outcome.

        The scheduler records every slot first and re-raises the exception afterwards.
        """
        try:
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            ok = self._execute_single_task(
                task_slug,
                worktree_dir=slot_path,
                dispatcher=self._make_slot_dispatcher(slot_path),
                slot=slot_idx,
                wave=wave,
            )
        except BaseException as exc:
            return _SlotOutcome(slot_idx, task_slug, False, exc)
        return _SlotOutcome(slot_idx, task_slug, bool(ok))

    def _settle_slot_outcome(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        outcome: _SlotOutcome,
        *,
        wave: int | None,
        merge_lock: threading.Lock,
    ) -> bool:
        """Record one finished slot: merge a success, or mark the slot failed and keep its work.

        Return True only when the task merged; every other path leaves the slot `failed`.
        """
        slot_idx, task_slug = outcome.slot_idx, outcome.task_slug
        slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
        if outcome.ok:
            with merge_lock:
                merged = pool_mod.merge_slot(
                    repo_root,
                    self.epic_slug,
                    self.epic_slug,
                    slot=slot_idx,
                    task_id=task_slug,
                    epic_worktree_root=epic_wt,
                    active_wave=wave,
                )
                with self._audit_notes_lock:
                    pending_notes = self._pending_audit_notes.pop(task_slug, [])
                if merged and pending_notes:
                    append_fn = (
                        getattr(pool_mod, "append_review_audit_note", None)
                        or _manage_worker_pool().append_review_audit_note
                    )
                    for audit_entry in pending_notes:
                        append_fn(
                            repo_root,
                            epic_wt,
                            self.epic_slug,
                            self.epic_slug,
                            task_slug,
                            audit_entry,
                            commit=True,
                        )
            if merged:
                if task_slug not in self.state.completed_tasks:
                    self.state.completed_tasks.append(task_slug)
                self.save_state()
                return True
            self._sync_slot_idle(
                pool_mod,
                repo_root,
                slot_idx,
                epic_branch,
                reset_worktree=False,
                status="failed",
                task_id=task_slug,
            )
            self.state.last_error = (
                f"Slot {slot_idx} merge failed for task {task_slug}; "
                f"slot preserved: {slot_path}"
            )
            self.save_state()
            return False
        with self._audit_notes_lock:
            self._pending_audit_notes.pop(task_slug, None)
        self._sync_slot_idle(
            pool_mod,
            repo_root,
            slot_idx,
            epic_branch,
            reset_worktree=False,
            status="failed",
            task_id=task_slug,
        )
        if (
            not self._halted_by_stop
            and self.state.active_stage != StageName.HALTED.value
        ):
            self._record_task_failure_error(
                task_slug,
                slot_path=slot_path,
                detail=(
                    f"{task_slug} raised {_exception_detail(outcome.error)}"
                    if outcome.error is not None
                    else None
                ),
            )
        return False
```

**R13. Replace `_run_pool_batch` (`:4810-4953`).**
```python
    def _run_pool_batch(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        pending_batch: list[str],
        wave_num: int | None = None,
    ) -> bool:
        """Execute one DAG wave batch across isolated pool slots and serialize merges.

        Every worker is awaited and recorded before this returns or re-raises: successes merge,
        and failed, raising or interrupted workers leave their slot `failed` with its work kept.
        """
        for slot_idx, task_slug in enumerate(pending_batch, start=1):
            try:
                synced_ok = self._sync_slot_for_task(
                    pool_mod, repo_root, slot_idx, epic_branch, task_slug, wave_num
                )
            except Exception as exc:
                slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
                prior = (self.state.last_error or "").strip()
                detail = str(exc)
                if prior and prior not in detail:
                    self.state.last_error = (
                        f"{prior}; {detail}; slot preserved: {slot_path}"
                    )
                else:
                    self.state.last_error = f"{detail}; slot preserved: {slot_path}"
                self.save_state()
                return False
            if not synced_ok:
                self.state.last_error = (
                    f"Failed to sync pool slot {slot_idx} to {epic_branch}"
                )
                self.save_state()
                return False

        outcomes: list[_SlotOutcome] = []
        interrupt: BaseException | None = None
        if len(pending_batch) == 1:
            outcomes.append(
                self._run_task_in_slot(pool_mod, repo_root, 1, pending_batch[0], wave_num)
            )
        else:
            executor = ThreadPoolExecutor(max_workers=len(pending_batch))
            try:
                futures = [
                    executor.submit(
                        self._run_task_in_slot,
                        pool_mod,
                        repo_root,
                        idx,
                        task_slug,
                        wave_num,
                    )
                    for idx, task_slug in enumerate(pending_batch, start=1)
                ]
                try:
                    wait_futures(futures)
                except BaseException as exc:
                    # Ctrl-C or a signal handler's SystemExit while waiting: stop the live workers first.
                    interrupt = exc
                    self._dispatch_supervisor.stop(type(exc).__name__)
                    wait_futures(futures)
                outcomes = [future.result() for future in futures]
            finally:
                executor.shutdown(wait=True)

        merge_lock = threading.Lock()
        all_merged = True
        settle_error: Exception | None = None
        # Failed slots are marked before any merge, so a crash during a merge cannot leave one resettable.
        for outcome in sorted(outcomes, key=lambda item: (item.ok, item.slot_idx)):
            try:
                merged = self._settle_slot_outcome(
                    pool_mod,
                    repo_root,
                    epic_wt,
                    epic_branch,
                    outcome,
                    wave=wave_num,
                    merge_lock=merge_lock,
                )
            except Exception as exc:
                merged = False
                settle_error = settle_error or exc
            all_merged = all_merged and merged
        worker_error = next(
            (
                item.error
                for item in sorted(outcomes, key=lambda item: item.slot_idx)
                if item.error is not None
            ),
            None,
        )
        raised = interrupt or worker_error or settle_error
        if raised is not None:
            raise raised
        return all_merged
```
Successes after a failed slot now merge, as the DAG scheduler already does. This closes round 1 residual 1.

**R14. `_run_dag_ready_queue_pool` (`:4955-5251`). Targeted edits; the loop body keeps its indentation.**
- **D1.** Delete the inner `def run_in_slot(...)` (`:4987-4999`).
- **D2.** Change the `in_flight` annotation (`:4978-4980`) to `dict[int, tuple[Future[_SlotOutcome], str, list[str], int]]`.
- **D3.** After `failed = False` (`:4985`) add `first_error: BaseException | None = None`.
- **D4.** Replace `with ThreadPoolExecutor(max_workers=pool_size) as executor:` (`:5001`) with these two lines at the same indentation:
```python
        executor = ThreadPoolExecutor(max_workers=pool_size)
        try:
```
- **D5.** Replace the `pool_mod.sync_slot(...)` call (`:5070-5079`) with:
```python
                                    synced_ok = self._sync_slot_for_task(
                                        pool_mod,
                                        repo_root,
                                        slot_idx,
                                        current_base_ref,
                                        tid,
                                        wave_num,
                                    )
```
- **D6.** Replace `fut = executor.submit(run_in_slot, slot_idx, tid, wave_num)` (`:5106-5108`) with `fut = executor.submit(self._run_task_in_slot, pool_mod, repo_root, slot_idx, tid, wave_num)`.
- **D7.** Replace `:5136-5215`, from `_, _, ok = fut.result()` through `self.save_state()`. Keep `:5135` above it and `epic_branch = self._resolve_epic_base_ref(...)` (`:5216`) and the rest below it. New text:
```python
                    outcome = fut.result()
                    if outcome.error is not None and first_error is None:
                        first_error = outcome.error
                    try:
                        merged = self._settle_slot_outcome(
                            pool_mod,
                            repo_root,
                            epic_wt,
                            epic_branch,
                            outcome,
                            wave=task_wave,
                            merge_lock=merge_lock,
                        )
                    except Exception as exc:
                        merged = False
                        if first_error is None:
                            first_error = exc
                    if not merged:
                        failed = True
                        stop_new_launches = True
                        continue

                    completed.add(task_slug)
```
- **D8.** After the last line of the `while` body (`:5249`), at the indentation of `try:`, add the block below. It replaces `return not failed and not remaining` (`:5251`).
```python
        except BaseException as exc:
            # Ctrl-C, a signal handler's SystemExit or an error on this thread: stop the live
            # workers, then record each one before the exception leaves.
            self._dispatch_supervisor.stop(type(exc).__name__)
            for slot_idx in sorted(in_flight):
                fut, _, _, task_wave = in_flight[slot_idx]
                with contextlib.suppress(Exception):
                    self._settle_slot_outcome(
                        pool_mod,
                        repo_root,
                        epic_wt,
                        epic_branch,
                        fut.result(),
                        wave=task_wave,
                        merge_lock=merge_lock,
                    )
            raise
        finally:
            executor.shutdown(wait=True)

        if first_error is not None:
            raise first_error
        return not failed and not remaining
```
The early `return False` statements inside the loop run only when nothing is in flight and no worker error was captured, because a captured error sets `stop_new_launches`.

**R15. `step_implementation`, sequential branch (`:5290`).** Replace `success = self._execute_single_task(task_slug)` with:
```python
                try:
                    success = self._execute_single_task(task_slug)
                except BaseException as exc:
                    if (
                        not self._halted_by_stop
                        and self.state.active_stage != StageName.HALTED.value
                    ):
                        self._record_task_failure_error(
                            task_slug, detail=_exception_detail(exc)
                        )
                    raise
```

#### Cross-plan interface (the other planner's files)

- **X1.** The runner's SIGTERM/SIGHUP handler (other plan, process entry point) should raise `SystemExit(128 + signum)` or `KeyboardInterrupt` on the main thread, as `agy_dispatch._install_worker_sigterm_handler` does today. The schedulers in R13 and R14 turn that into stop, await, settle and re-raise. The handler may call `runner._dispatch_supervisor.stop(<signal name>)` first; that call is idempotent and re-entrant. It must not call `save_state` (see R8). If it exits the process directly, nothing is settled, and the `runner_pid` stamp protects the slots on resume.
- **X2.** `agy_dispatch._execute_launch` must reap the tree on every exception that leaves its loop, `KeyboardInterrupt` and `SystemExit` included. The reap must happen before its `finally` clears `active_proc_holder` (`scripts/agy_dispatch.py:1199`) and before the caller releases `agy-direct-<host>.lock` or the profile lease. Today only `TimeoutExpired` reaps there (`:1185-1197`). This is the pooled twin of R5.
- **X3.** `agy_dispatch.terminate_active_workers()`: a module-level, thread-safe, idempotent function that reaps every tree this process's `agy_dispatch` is supervising, from any thread. `_DispatchSupervisor.stop()` reaches it through `getattr`. If the other plan names it differently, change that one name. If the other plan provides none, residual 4 applies.
- **X4.** Both plans edit `lifecycle_runner.py`. Neither should edit the other's functions. If both add a registry of runner dispatch processes, keep `_DispatchSupervisor` for direct dispatches and the other plan's registry for `agy_dispatch`.

#### Callers that can reset or reinitialise a slot

Before → after, per recorded status.

| Caller | `idle` / `initializing` | `working` / `review`, no `runner_pid` | `working` / `review` with `runner_pid` | `failed` or `preserved_failed` | entry missing, unreadable or invalid | slot dir is not its own worktree |
|---|---|---|---|---|---|---|
| `sync_slot` reset: CLI `sync` (`:3877`), runner wave start via `_sync_slot_for_task` | reset → reset | reset → reset | reset → refused if it holds work, reset if clean | refused if work → same | refused if work, ghost reset → same | git ran in the enclosing checkout → `SLOT_NOT_A_WORKTREE` |
| `sync_slot(force_reset=True)` (CLI `--force-reset`) | reset → reset | reset → reset | reset → reset | reset → reset | reset → reset | enclosing checkout reset → `SLOT_NOT_A_WORKTREE` |
| `init_slots` (CLI `init` `:3856`, runner `_init_pool_slots`): no git reset, but rewrites the entry to `idle` | re-seed → re-seed | re-seed → re-seed | re-seed (erased the only marker) → refused if work | refused if work → same | refused if work, ghost swept → same | kept, git untouched → same; the first `sync` then refuses |
| Runner pre-check `_find_preserved_failed_slot` (halts before `init`) | pass → pass | pass → pass | pass → halt if work | halt if work → same | halt if work → same | its own copy of the rule → the pool predicate |
| `merge_slot` (`:2075`), `_reset_slot_heartbeat_idle` (`:2443`) | write `idle` after a successful merge; never reset the worktree; unchanged | | | | | |
| `finalize_slot` (`:2497`) | merges and commits; `git reset -q HEAD -- paths` (`:2781`) only unstages; unchanged | | | | | |
| `cleanup_slots_report` (`:2981`) | removes only clean, merged slots; `--discard-unmerged` force-removes on an explicit flag; unchanged | | | | | |
| `_ws.sweep_ghost_worktrees` (`_worktree_storage.py:3933`), `worktree_gc.py --apply` (`:761`) | remove only ghosts and `MERGED_CLEAN` entries; live `working` / `review` entries stay protected (`_has_live_heartbeat`, `:153`); unchanged | | | | | |

#### Failure-path matrix

Process tree, lock and output depend on the CLI path. Slot status, the slot stamp, uncommitted work and the other workers depend on the scheduler. The matrix therefore has two tables, which together cover every cell.

- ✗ marks a wrong cell.
- `Rn` / `Dn` names the edit that fixes it; `X` names the other plan's item; `res n` names a residual risk.
- "Reaped" means `_process_safety.terminate_process_tree` ran.

**A. CLI path, per way a worker ends (before → after).**

Columns:
- **direct, communicate**: claude, codex or kiro with `--idle-timeout 0`, or a stubbed `Popen`.
- **direct, streaming**: the default for claude, codex and kiro.
- **pooled agy**: runner side of `_dispatch_via_pool` → `agy_dispatch.run_on_pool`.

| Way it ends | direct, communicate | direct, streaming | pooled agy |
|---|---|---|---|
| success | Root exits; descendants that outlive it keep running (res 1); no lock; output kept → same | Same; reader join ≤ 2 s; a descendant holding the pipes truncates output after 2 s (res 2) → same | `agy_dispatch` frees lock and lease after the exit; output read from the log → same |
| non-zero exit | As success; rc returned → same | As success → same | As success → same |
| hard timeout | Reaped; ✗ stdout dropped, stderr only the timeout line, log the same → R5: reaped; both streams, teardown output and large output kept; drain ≤ 2 s; timeout line appended; log complete | Reaped; partial output kept (joins ≤ 1 s each) → same | Reaped by `agy_dispatch`; lock freed after the reap; output from the log → same |
| idle stall | Not supervised on this path | Reaped; partial output kept → same | Liveness probe, reaped, logged → same |
| low disk | No mid-run disk watchdog (res 3; runner checks the disk budget before init and before each wave) | Same (res 3) | `low_disk` abort, reaped, logged → same |
| exception while the process runs | ✗ returned 1 without reaping; tree orphaned; output dropped → R5: reaped, drained, logged, returns 1 | ✗ same → R5: reaped, partial output kept, logged | ✗ the `finally` clears the holder without reaping, and the lock or lease is freed while the tree runs → X2 (res 4 if absent) |
| failure to start | No process; "not found" or "Failed to spawn" logged and returned → MODEL_UNAVAILABLE halt; unchanged | Same | `agy_dispatch` returns 127/1; unchanged |
| SIGTERM on the supervisor | ✗ default action kills the runner; children in their own session survive; output lost → with X1: main-thread dispatch reaped by R5; worker threads reaped by `_DispatchSupervisor.stop()` (R6, R13, R14) | Same → same | ✗ same → X1 + X3; X2 for the main-thread case |
| SIGHUP on the supervisor | As SIGTERM | As SIGTERM | As SIGTERM |
| Ctrl-C on the supervisor | ✗ main thread: `KeyboardInterrupt` left without reaping, no log; ✗ worker threads: the executor waited up to `timeout_seconds` while the processes ran → R5 reaps the main-thread case; `stop()` reaps worker threads within ~1.5 s each, stderr gets `dispatch cancelled: runner stopping (KeyboardInterrupt)` | Same → same | ✗ same → X2 (main thread), X3 (worker threads); otherwise waits for the agy limits (res 4) |

**B. Scheduler, per way a worker ends (before → after).**

What each cell tracks: slot status and the `runner_pid` stamp, uncommitted work, the other workers, and the error the user sees.

| Way it ends | batch, two or more tasks (worker threads) | batch, one task (main thread) / sequential, no pool | DAG ready queue |
|---|---|---|---|
| success | ✗ merged only up to the first failed slot; later successes stay `working` and a resume resets them → R13: every success merges; `idle`, stamp cleared | Merged → same. Sequential: committed in place, no slot. | Merged → same |
| non-zero exit, timeout, idle, low disk (`False`) | `failed`, work kept, `last_error` set → same, through `_settle_slot_outcome` | Same | Same |
| exception in a worker (any `BaseException`) | ✗ `future.result()` aborts; no slot recorded, all `working`, siblings not merged; resume `init` + reset wipes dirty work and unmerged commits → R12–R13: captured per worker; siblings awaited; failures `failed` with work kept; successes merged; original exception re-raised with its traceback; `last_error` names task and exception | ✗ escaped and slot left `working` → R12–R13 as for the batch. Sequential: ✗ `last_error` not recorded → R15 records it, then re-raises. | ✗ same at `:5136` → R14 (D7) |
| failure to start the process | `False` → `failed`; unchanged | Same | Same |
| failure to start a worker thread | ✗ exception; synced slots `working` with no stamp → the stamp makes the resume guard judge them by git state; outcomes of workers already running stay unrecorded (res 6) | n/a | ✗ same → the D8 handler stops and settles the in-flight workers, then re-raises |
| SIGTERM / SIGHUP on the supervisor | ✗ runner dies; `working` slots with no stamp; resume wipes them → with X1: stop, await, settle, re-raise. Without X1, or on SIGKILL: the stamp makes resume, `init` and `sync` judge by git state; work → `SLOT_PRESERVED_FAILED`; clean → reused with no manual step | Same | Same |
| Ctrl-C on the supervisor | ✗ hang until workers finish, then exception with slots unrecorded → R13: stop, await, settle, re-raise; work kept; finished successes merged | ✗ `KeyboardInterrupt` out of dispatch; slot left `working` → R5 + R12: reaped, slot `failed`, re-raised | ✗ as batch → R14 (D8) |

Locks:
- `_pool_state_lock`, `_devtool_memory_lock`, `merge_lock`, `_audit_notes_lock`, `_state_file_lock` and the supervisor's `RLock` are context managers, released on any exception.
- On process death the kernel frees every `flock`.
- The `agy-direct-<host>.lock` and profile leases belong to `agy_dispatch` (X2).

#### Regression tests

All new tests call production code. None uses a fixed sleep for synchronisation: they use `threading.Event`, or a condition poll with a deadline (`_wait_until`). Every process a test starts is killed by PID in a `finally`, so it is reaped even when the test fails. No new bracketed scenario IDs.

The code below is not wrapped to the default 88 columns. After pasting it, run `ruff format` on both test files, before the `--check` in the lint command.

##### `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`

Add imports in sorted order: `import contextlib` (after `from concurrent.futures ...`), `import signal` (after `import shutil`), `import threading` (after `import sys`), and change `from unittest.mock import patch` to `from unittest.mock import MagicMock, patch`. Then append:
```python
def _wait_until(condition: Any, *, timeout: float = 30.0) -> None:
    """Poll `condition` until it holds; fail the test once `timeout` passes."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            pytest.fail(f"condition not met within {timeout}s")
        time.sleep(0.02)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_group(pid: int) -> None:
    """SIGKILL a session this test started, by its leader's pid."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGKILL)


def _slot_entry_for(repo: Path, epic: str, task_id: str) -> dict[str, Any]:
    return dict(
        next(v for v in _slot_heartbeat(repo, epic).values() if v.get("task_id") == task_id)
    )


def _commit_in_slot(executed: list[str]) -> Any:
    """`_execute_single_task` stub that commits a finished task in its slot."""

    def execute(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text("DONE = 1", encoding="utf-8")
        _git(worktree_dir, "add", "-A")
        _git(worktree_dir, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")
        executed.append(task_slug)
        return True

    return execute


@pytest.mark.parametrize("scheduler", ["dag", "batch"])
@pytest.mark.parametrize(
    "error",
    [RuntimeError("worker crashed after editing its slot"), KeyboardInterrupt(), SystemExit(3)],
    ids=["RuntimeError", "KeyboardInterrupt", "SystemExit"],
)
def test_runner_records_every_slot_when_a_worker_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scheduler: str,
    error: BaseException,
) -> None:
    """A raising worker's slot keeps its work, its sibling still merges, and the error reaches the caller."""
    epic = f"demo_raise_{scheduler}"
    tasks = ["task_01_raise", "task_02_ok"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    sibling_started = threading.Event()
    raising = threading.Event()

    def raise_in_one_slot(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        if task_slug == tasks[0]:
            (worktree_dir / "src" / f"{task_slug}.py").write_text(
                "UNFINISHED = 1", encoding="utf-8"
            )
            assert sibling_started.wait(timeout=30)
            raising.set()
            raise error
        sibling_started.set()
        assert raising.wait(timeout=30)
        (worktree_dir / "src" / f"{task_slug}.py").write_text("DONE = 1", encoding="utf-8")
        _git(worktree_dir, "add", "-A")
        _git(worktree_dir, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")
        return True

    def new_runner() -> Any:
        runner = _new_runner(epic_wt, epic)
        if scheduler == "batch":
            monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])
        return runner

    runner = new_runner()
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=raise_in_one_slot,
    ):
        with pytest.raises(type(error)) as raised:
            runner.step_implementation()
    assert raised.value is error
    entry = _slot_entry_for(repo, epic, tasks[0])
    assert entry["status"] == "failed", entry
    assert entry["preserved_failed"] is True
    work_file = Path(entry["path"]) / "src" / f"{tasks[0]}.py"
    assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"
    assert tasks[1] in runner.state.completed_tasks
    assert (epic_wt / "src" / f"{tasks[1]}.py").read_text(encoding="utf-8") == "DONE = 1"
    assert runner.state.last_error is not None
    assert f"{tasks[0]} raised {type(error).__name__}" in runner.state.last_error

    executed: list[str] = []
    resumed = new_runner()
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        assert not resumed.step_implementation()
    assert executed == []
    assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
    assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"


@pytest.mark.parametrize(
    "error",
    [RuntimeError("worker crashed after editing its slot"), KeyboardInterrupt(), SystemExit(3)],
    ids=["RuntimeError", "KeyboardInterrupt", "SystemExit"],
)
def test_single_task_batch_records_its_slot_when_the_worker_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    """A one-task batch runs on the runner's own thread; a raise there still leaves the slot `failed`."""
    epic = "demo_raise_single"
    task = "task_01_raise"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, [task])

    def raise_after_edit(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = (self_r, dispatcher)
        assert worktree_dir is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text("UNFINISHED = 1", encoding="utf-8")
        raise error

    runner = _new_runner(epic_wt, epic)
    monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [[task]])
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=raise_after_edit,
    ):
        with pytest.raises(type(error)) as raised:
            runner.step_implementation()
    assert raised.value is error
    entry = _slot_entry_for(repo, epic, task)
    assert entry["status"] == "failed", entry
    assert (Path(entry["path"]) / "src" / f"{task}.py").read_text(
        encoding="utf-8"
    ) == "UNFINISHED = 1"


_PID_THEN_WAIT_CHILD = """
import os, sys, time
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write(str(os.getpid()))
time.sleep(60)
"""


@pytest.mark.parametrize("scheduler", ["dag", "batch"])
def test_ctrl_c_while_workers_run_reaps_them_and_records_their_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scheduler: str
) -> None:
    """Ctrl-C on the scheduler thread reaps every live worker, records each slot, then reaches the caller."""
    epic = f"demo_ctrl_c_{scheduler}"
    tasks = ["task_01_a", "task_02_b"]
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, tasks)
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    results: list[tuple[int, str]] = []

    def dispatch_a_real_child(
        self_r: Any,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: Any = None,
        **_kw: Any,
    ) -> bool:
        _ = self_r
        assert worktree_dir is not None and dispatcher is not None
        (worktree_dir / "src" / f"{task_slug}.py").write_text("STARTED = 1", encoding="utf-8")
        rc, _out, err = dispatcher.dispatch(
            sys.executable,
            ["-c", _PID_THEN_WAIT_CHILD, str(pid_dir / f"{task_slug}.pid")],
            "",
        )
        results.append((rc, err))
        return rc == 0

    real_wait = lifecycle_runner.wait_futures
    interrupted = threading.Event()

    def ctrl_c_once_both_children_run(fs: Any, *args: Any, **kwargs: Any) -> Any:
        if not interrupted.is_set():
            interrupted.set()
            _wait_until(lambda: len(list(pid_dir.glob("*.pid"))) == len(tasks))
            raise KeyboardInterrupt
        return real_wait(fs, *args, **kwargs)

    monkeypatch.setattr(lifecycle_runner, "wait_futures", ctrl_c_once_both_children_run)
    runner = _new_runner(epic_wt, epic)
    runner.config.timeout_seconds = 30
    runner.config.idle_timeout_seconds = 60.0
    if scheduler == "batch":
        monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])
    started = time.monotonic()
    try:
        with patch.object(
            lifecycle_runner.LifecycleRunner,
            "_execute_single_task",
            autospec=True,
            side_effect=dispatch_a_real_child,
        ):
            with pytest.raises(KeyboardInterrupt):
                runner.step_implementation()
        assert time.monotonic() - started < 15, "workers were awaited, not stopped"
        child_pids = [int(p.read_text(encoding="utf-8")) for p in pid_dir.glob("*.pid")]
        assert len(child_pids) == len(tasks)
        assert [pid for pid in child_pids if _pid_alive(pid)] == []
        assert len(results) == len(tasks)
        for rc, err in results:
            assert rc != 0
            assert "dispatch cancelled: runner stopping (KeyboardInterrupt)" in err
        for task_id in tasks:
            entry = _slot_entry_for(repo, epic, task_id)
            assert entry["status"] == "failed", entry
            assert (Path(entry["path"]) / "src" / f"{task_id}.py").read_text(
                encoding="utf-8"
            ) == "STARTED = 1"
    finally:
        for pid_file in pid_dir.glob("*.pid"):
            _kill_group(int(pid_file.read_text(encoding="utf-8")))


_TIMEOUT_CHILD = """
import os, signal, sys, time

def _on_term(*_args):
    print("teardown stdout", flush=True)
    print("teardown stderr", file=sys.stderr, flush=True)
    raise SystemExit(0)

signal.signal(signal.SIGTERM, _on_term)
print("partial stdout diagnostic", flush=True)
print("partial stderr diagnostic", file=sys.stderr, flush=True)
print("x" * 1048576, flush=True)
if sys.argv[1] != "-":
    first = os.fork()
    if first == 0:
        os.setsid()
        if os.fork() == 0:
            with open(sys.argv[1], "w", encoding="utf-8") as fh:
                fh.write(str(os.getpid()))
            time.sleep(20)
        os._exit(0)
    os.waitpid(first, 0)
time.sleep(30)
"""


@pytest.mark.parametrize("idle_timeout", [None, 30.0], ids=["communicate", "streaming"])
@pytest.mark.parametrize(
    "escaped_grandchild", [False, True], ids=["tree_reaped", "grandchild_holds_pipes"]
)
def test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log(
    tmp_path: Path, idle_timeout: float | None, escaped_grandchild: bool
) -> None:
    """A timed-out direct dispatch returns and logs what both streams carried, within a bounded drain."""
    gc_file = tmp_path / "grandchild.pid"
    log_path = tmp_path / "dispatch.log"
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=1, idle_timeout_seconds=idle_timeout
    )
    disp.set_dispatch_context(binding=None, mode="write", owner={}, log_path=log_path)
    started = time.monotonic()
    try:
        rc, out, err = disp.dispatch(
            sys.executable,
            ["-c", _TIMEOUT_CHILD, str(gc_file) if escaped_grandchild else "-"],
            "",
        )
        elapsed = time.monotonic() - started
    finally:
        disp.clear_dispatch_context()
        if gc_file.is_file():
            _kill_group(int(gc_file.read_text(encoding="utf-8")))
    assert rc == 124
    assert elapsed < 8, f"teardown drain was not bounded: {elapsed:.1f}s"
    assert "partial stdout diagnostic" in out
    assert "x" * 1048576 in out
    assert "partial stderr diagnostic" in err
    assert "Process timeout: execution timed out after 1s" in err
    if not escaped_grandchild:
        assert "teardown stdout" in out
        assert "teardown stderr" in err
    log_text = log_path.read_text(encoding="utf-8")
    for needle in ("partial stdout diagnostic", "partial stderr diagnostic", "exit_code=124"):
        assert needle in log_text


def test_direct_dispatch_timeout_keeps_text_output_a_stubbed_process_carries(
    tmp_path: Path,
) -> None:
    """A `TimeoutExpired` carrying text, as a stubbed process raises it, keeps both streams."""
    proc = MagicMock()
    proc.communicate.side_effect = subprocess.TimeoutExpired(
        "claude", 0.1, output="partial stdout diagnostic", stderr="partial stderr diagnostic"
    )
    disp = lifecycle_runner.ModelDispatcher(
        worktree_dir=tmp_path, timeout_seconds=1, idle_timeout_seconds=None
    )
    with (
        patch.object(lifecycle_runner.subprocess, "Popen", return_value=proc),
        patch.object(lifecycle_runner.ModelDispatcher, "_terminate_pgid_safely") as teardown,
    ):
        rc, out, err = disp.dispatch("claude", ["-p"], "hello")
    teardown.assert_called_once_with(proc)
    assert rc == 124
    assert out == "partial stdout diagnostic"
    assert "partial stderr diagnostic" in err
    assert "Process timeout" in err


_CTRL_C_DRIVER = """
import importlib.util, sys
from pathlib import Path

runner_path, workdir, pid_file, idle = sys.argv[1:5]
spec = importlib.util.spec_from_file_location("lifecycle_runner", runner_path)
runner = importlib.util.module_from_spec(spec)
sys.modules["lifecycle_runner"] = runner
spec.loader.exec_module(runner)
child = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
dispatcher = runner.ModelDispatcher(
    worktree_dir=Path(workdir), timeout_seconds=60, idle_timeout_seconds=float(idle) or None
)
dispatcher.dispatch(sys.executable, ["-c", child, pid_file], "")
"""


@pytest.mark.parametrize("idle_timeout", ["0", "30"], ids=["communicate", "streaming"])
def test_ctrl_c_during_a_main_thread_dispatch_reaps_the_worker(
    tmp_path: Path, idle_timeout: str
) -> None:
    """Ctrl-C while the runner's own thread waits on a worker kills the worker's process tree."""
    driver_file = tmp_path / "driver.py"
    driver_file.write_text(_CTRL_C_DRIVER, encoding="utf-8")
    pid_file = tmp_path / "worker.pid"
    driver = subprocess.Popen(
        [
            sys.executable,
            str(driver_file),
            str(LIFECYCLE_SCRIPTS / "lifecycle_runner.py"),
            str(tmp_path),
            str(pid_file),
            idle_timeout,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    worker_pid: int | None = None
    try:
        _wait_until(
            lambda: (
                pid_file.is_file() and pid_file.read_text(encoding="utf-8").strip() != ""
            )
            or driver.poll() is not None
        )
        assert pid_file.is_file(), "driver exited before its worker started"
        worker_pid = int(pid_file.read_text(encoding="utf-8"))
        os.kill(driver.pid, signal.SIGINT)
        driver.communicate(timeout=20)
        alive_pid = worker_pid
        _wait_until(lambda: not _pid_alive(alive_pid), timeout=5)
    finally:
        if driver.poll() is None:
            _kill_group(driver.pid)
            driver.communicate(timeout=5)
        if worker_pid is not None:
            _kill_group(worker_pid)


_KILLED_RUNNER_DRIVER = """
import importlib.util, sys, threading
from pathlib import Path

runner_path, epic_wt, epic, marker, mode = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("lifecycle_runner", runner_path)
lr = importlib.util.module_from_spec(spec)
sys.modules["lifecycle_runner"] = lr
spec.loader.exec_module(lr)


def block_in_slot(self, task_slug, worktree_dir=None, dispatcher=None, **_kw):
    if mode == "dirty":
        (Path(worktree_dir) / "src" / f"{task_slug}.py").write_text("UNFINISHED = 1", encoding="utf-8")
    Path(marker).write_text("running", encoding="utf-8")
    threading.Event().wait()
    return False


lr.LifecycleRunner._execute_single_task = block_in_slot
runner = lr.LifecycleRunner(root=Path(epic_wt), epic_slug=epic)
runner.quota_gate = lambda *_a, **_kw: 0
runner.step_implementation()
"""


@pytest.mark.parametrize("slot_state", ["dirty", "clean"])
def test_resume_after_the_runner_is_killed_mid_task_judges_the_slot_by_its_git_state(
    tmp_path: Path, slot_state: str
) -> None:
    """A slot a killed runner left `working` keeps its work on resume; a clean one is reused with no repair."""
    epic = f"demo_killed_{slot_state}"
    task = "task_01_killed"
    repo, epic_wt = _seed_runner_epic(tmp_path, epic, [task])
    driver_file = tmp_path / "runner_driver.py"
    driver_file.write_text(_KILLED_RUNNER_DRIVER, encoding="utf-8")
    marker = tmp_path / "worker_running"
    driver_log = tmp_path / "runner_driver.log"
    with driver_log.open("w", encoding="utf-8") as log_fh:
        driver = subprocess.Popen(
            [
                sys.executable,
                str(driver_file),
                str(LIFECYCLE_SCRIPTS / "lifecycle_runner.py"),
                str(epic_wt),
                epic,
                str(marker),
                slot_state,
            ],
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_until(lambda: marker.is_file() or driver.poll() is not None, timeout=60)
            assert marker.is_file(), driver_log.read_text(encoding="utf-8")
        finally:
            _kill_group(driver.pid)
            driver.wait(timeout=10)
    entry = _slot_entry_for(repo, epic, task)
    assert entry["status"] == "working"
    assert entry["runner_pid"] == driver.pid
    work_file = Path(entry["path"]) / "src" / f"{task}.py"

    executed: list[str] = []
    resumed = _new_runner(epic_wt, epic)
    with patch.object(
        lifecycle_runner.LifecycleRunner,
        "_execute_single_task",
        autospec=True,
        side_effect=_commit_in_slot(executed),
    ):
        ok = resumed.step_implementation()
    if slot_state == "dirty":
        assert not ok
        assert executed == []
        assert "SLOT_PRESERVED_FAILED" in (resumed.state.last_error or "")
        assert work_file.read_text(encoding="utf-8") == "UNFINISHED = 1"
    else:
        assert ok, resumed.state.last_error
        assert executed == [task]
        assert task in resumed.state.completed_tasks


def test_sequential_task_exception_is_recorded_before_it_reaches_the_caller(
    tmp_path: Path,
) -> None:
    """Without a pool, a raising task still names itself and the error in `last_error`."""
    (tmp_path / ".devtool" / "state").mkdir(parents=True)
    runner = lifecycle_runner.LifecycleRunner(root=tmp_path, epic_slug="demo_sequential")
    runner.quota_gate = lambda *_a, **_kw: 0
    runner.state.task_order = ["task_01_seq"]
    boom = RuntimeError("sequential worker crashed")
    with patch.object(runner, "_execute_single_task", side_effect=boom):
        with pytest.raises(RuntimeError) as raised:
            runner.step_implementation()
    assert raised.value is boom
    assert runner.state.last_error is not None
    assert "task_01_seq" in runner.state.last_error
    assert "RuntimeError: sequential worker crashed" in runner.state.last_error
```

##### `tests/test_dspf_pool_slug_and_observations_integration.py` (append)

```python
def test_runner_owned_working_slot_keeps_its_work_through_init_and_sync(
    tmp_path: Path,
) -> None:
    """A `working` slot stamped by a lifecycle runner is judged by its git state, not its status."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01", "task_02"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=2)
    for slot, task_id in ((1, "task_01"), (2, "task_02")):
        assert manage_worker_pool.sync_slot(
            repo,
            "demo_epic",
            "demo-epic",
            slot,
            task_id=task_id,
            status="working",
            runner_pid=os.getpid(),
        )
    assert _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["runner_pid"] == os.getpid()
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    kept = slot1 / "src" / "task_01.py"
    kept.write_text("KEEP_ME = True\n", encoding="utf-8")

    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=2)
    assert _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["status"] == "working"
    with pytest.raises(manage_worker_pool.PoolError, match="lifecycle runner"):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )

    _git(slot1, "add", "-A", home=home)
    _git(slot1, "commit", "-q", "-m", "[DEMO] Unmerged slot work", home=home)
    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.sync_slot(repo, "demo_epic", "demo-epic", 1, status="idle")
    assert kept.read_text(encoding="utf-8") == "KEEP_ME = True\n"

    # A runner-stamped slot that holds no work is reused without --force-reset.
    assert (
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 2, task_id="task_02", status="working"
        )
        is True
    )


def test_reset_refuses_a_slot_directory_that_is_not_its_own_worktree(
    tmp_path: Path,
) -> None:
    """A reset never runs git in a plain slot directory, which would act on the main checkout."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / "src").mkdir(parents=True)
    (slot1 / "src" / "notes.py").write_text("NOTES = 1\n", encoding="utf-8")
    (repo / "README.md").write_text("# Edited and uncommitted\n", encoding="utf-8")
    head_before = _git(repo, "rev-parse", "HEAD", home=home)

    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_NOT_A_WORKTREE"):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, status="idle", force_reset=True
        )
    with pytest.raises(manage_worker_pool.PoolError):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )
    assert _git(repo, "rev-parse", "HEAD", home=home) == head_before
    assert (repo / "README.md").read_text(encoding="utf-8") == "# Edited and uncommitted\n"
    assert (slot1 / "src" / "notes.py").read_text(encoding="utf-8") == "NOTES = 1\n"


def test_failed_slot_whose_only_untracked_entry_is_a_cache_mount_is_reusable(
    tmp_path: Path,
) -> None:
    """A materialized cache mount is not work, so a clean failed slot still resets."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    (main_wt / "node_modules" / "pkg").mkdir(parents=True)
    (main_wt / "node_modules" / "pkg" / "index.js").write_text(
        "module.exports = 1;\n", encoding="utf-8"
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    assert (slot1 / "node_modules").is_symlink()
    assert "?? node_modules" in _git(slot1, "status", "--porcelain", home=home).splitlines()
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="failed"
    )
    assert (
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )
        is True
    )
```

##### What fails before the fix

- `test_runner_records_every_slot_when_a_worker_raises`, all 6 cases: slots stay `working` and the sibling does not merge.
- `test_single_task_batch_records_its_slot_when_the_worker_raises`, all 3 cases: the slot stays `working`.
- `test_ctrl_c_while_workers_run_reaps_them_and_records_their_slots`, both cases. They wait for the 30 s dispatch timeout: DAG takes more than 15 s and leaves the slots `working`; batch never calls `wait_futures`, so it does not raise.
- `test_direct_dispatch_timeout_keeps_both_streams_in_result_and_log`: both `communicate` cases fail (stdout empty). The two `streaming` cases pass before the fix; they pin the streaming path.
- `test_direct_dispatch_timeout_keeps_text_output_a_stubbed_process_carries` fails (stdout empty).
- `test_ctrl_c_during_a_main_thread_dispatch_reaps_the_worker`, both cases: the worker survives.
- `test_resume_after_the_runner_is_killed_mid_task_judges_the_slot_by_its_git_state`, both cases: no `runner_pid`; without the guard the dirty case is wiped.
- `test_sequential_task_exception_is_recorded_before_it_reaches_the_caller`: `last_error` is not set.
- `test_runner_owned_working_slot_keeps_its_work_through_init_and_sync`: `runner_pid` is not accepted.
- `test_reset_refuses_a_slot_directory_that_is_not_its_own_worktree`: no refusal; git resets the temporary main checkout.
- `test_failed_slot_whose_only_untracked_entry_is_a_cache_mount_is_reusable`: the mount symlink counts as work.

#### Same-Family Enumeration

All line numbers are at `f125cd1e`. Round 3 should inspect each place listed.

**Slot heartbeat entry (status, `runner_pid`, `preserved_failed`)**
- Readers:
  - `manage_worker_pool.py:363` `_active_tasks_from_heartbeat`: lenient by design; unknown means "check git state".
  - `:110` `_collect_other_active_tasks`: status only.
  - `scripts/_worktree_storage.py:3894` `_live_heartbeat_slot_paths`: `working` / `review` stay live, so stamped slots are protected from ghost sweeps.
  - `scripts/worktree_gc.py:153` `_has_live_heartbeat`: same.
  - `skills/dev-implementation/resources/scripts/sync_task_status.py:617` and `run_task_checks.py:969`: active tasks only, never write slots.
  - `skills/check-tasks/resources/scripts/check_tasks.py:2308,3240,4363` and `scripts/resume_context.py:4468`: display only.
  - None validates keys, so the extra `runner_pid` key is safe.
- Writers:
  - `sync_slot` `:1552-1587`: stamps and replaces the entry.
  - `init_slots` `:1050-1056,1119-1137`: re-seeds, now only after the guard.
  - `merge_slot` `:2164-2189`: `idle`.
  - `_reset_slot_heartbeat_idle` `:2443-2477`: `idle`.
  - `cleanup_slots_report` `:3131-3138`: removes the entries of removed slots.
  - `_emit_pool_heartbeat` `:589-664` and `scripts/_state_envelope.py:858-1000`: whole-entry replace; the mirror merge at `:605-639` deep-copies entries intact.
  - Runner `_sync_slot_idle` `:4601-4636`: writes `failed` with no reset.
  - Runner wave starts at `:4822` and `:5070`: now `_sync_slot_for_task`.
- Predicate: `_preserved_slot_block_reason` `:1239`, the only one; the runner copy `:4655-4722` is replaced.

**Slot worktree resets and removals**
- `sync_slot` `:1327-1350`: guarded, plus the worktree check.
- `cleanup_slots_report` `:3079-3092`: `--force` only with `discard_unmerged`.
- Ghost sweeps: `manage_worker_pool.py:1073` and `_worktree_storage.py:3933-3960`.
- `finalize_slot` `:2781`: unstage only.
- `worktree_gc.py:761`: `MERGED_CLEAN` and ghosts only.
- Git writes in a slot dir that are not resets: `finalize_slot` commit `:2813` and `triage_fix_slot` `:1863`. See residual 7.

**Runner state and errors**
- `save_state` `:2249`: now locked.
- `_halt_with_decision` `:1854-1894`: saves from worker threads, under `_checkpoint_lock`.
- `_record_task_failure_error` `:4638`.
- `_halt_on_preserved_failed_slot` `:4724`.
- `completed_tasks` writers: batch `:4949`, DAG `:5213`, sequential `:5299`. The first two now go through `_settle_slot_outcome`.
- `run` `:2389-2414` and `_cleanup_armed_on_exception` `:1810`: still see the re-raised exception, and use `last_error`.

**Audit-note queue**
- `_record_or_queue_review_audit_note` `:3085-3105`: queues from worker threads.
- Pops at task start `:3291`.
- Scheduler pops `:4880,4914,5138,5173`: now in `_settle_slot_outcome`.

**Dispatch processes**
- `ModelDispatcher.dispatch` `:1266`.
- `_terminate_pgid_safely` `:1215`.
- `_dispatch_via_pool` `:1134-1212`: output from the log, unchanged.
- `scripts/agy_dispatch.py`: `_execute_launch` `:898-1199`, `_terminate_process_group` `:574`, `_install_worker_sigterm_handler` `:1326`. These are the other plan's; see X2 and X3.
- `scripts/_process_safety.py:328` `terminate_process_tree`: walks the PPID tree from a live root.
- `scripts/persona_config.py:1685` `classify_dispatch_failure`: "dispatch cancelled" is a `task_failure`, not `model_unavailable`.
- Every runner `subprocess.run` (`lifecycle_runner.py`, 78 sites): none passes `timeout`. The only runner paths that can time out are the two in `_supervise_direct` and the pooled path, so all three are covered.

**Locks**
- `_pool_state_lock` `:316`: `init_slots` now evaluates more git state inside it, only for stamped, failed or unknown slots.
- `_devtool_memory_lock` `:277`.
- `_checkpoint_lock`.
- New: `_state_file_lock`, the `_DispatchSupervisor` `RLock`, and the per-scheduler `merge_lock`.

**Callers of `_execute_single_task`:** `:4854`, `:4992`, `:5290`, all now covered.

#### Before/After Trace

- **Finding 2**
  - Before: worker A raises → `future.result()` re-raises → B is awaited but never recorded → both slots `working` → traceback. On `--resume`: pre-check skips `working` → `init_slots` writes `idle` → wave start `git reset --hard` / `git clean -fd` → A's edits and B's unmerged commit are gone.
  - After: A's exception becomes an outcome → B is awaited → A `failed` with its work kept, B merged → A's exception is re-raised with its traceback. On `--resume`: A halts with `SLOT_PRESERVED_FAILED`.
  - If the runner dies before settling (SIGKILL), both slots keep `working` with `runner_pid`. On resume the pre-check, `init_slots` and `sync_slot` each read the git state: dirty or unmerged → halt; clean → reused.
- **Finding 3**
  - Before: `TimeoutExpired` → tree reaped → `124, "", "Process timeout..."` → empty STDOUT logged.
  - After: tree reaped → `communicate(timeout=2)` returns all output, including what the tree wrote during teardown. An escaped pipe holder yields the bytes read so far after 2 s. Timeout line appended → `124, out, err` with both streams in the log. An `Exception`, `KeyboardInterrupt` or `SystemExit` takes the same reap-and-keep path; the last two are re-raised.

#### Convergence Options

1. **Chosen.** One settlement routine, a status that carries its writer, one shared predicate, and one guarded supervision exit.
   - Closes the reported paths plus round 1 residuals 1, 2 and 5, the sequential path, the main-thread Ctrl-C, the `save_state` race that can raise on the scheduler thread, and the mount false-positive.
   - Cost: about 250 production lines (mostly moved code in R5 and R13) and 24 new test cases.
2. **The reviewer's literal fixes:** wrap `future.result()`, and make `working` resettable only when clean. Rejected:
   - Making every `working` or `review` slot real-state-checked breaks two pre-epic pins: `test_trc_worker_pool_triage.py::test_trc_fallback_without_state_envelope_and_persona_config` resets a dirty `review` slot to `idle`, and `test_manage_worker_pool.py::test_sync_slot_working_and_review_statuses_preserve_uncommitted_changes` resets a dirty slot. Changing that rule would mean editing those tests, which needs ESCALATE.
   - It also leaves Ctrl-C hanging, the direct paths unreaped, and the sibling merges lost.
3. **Treat every `working` slot as unknown inside the runner's pre-check only.** Rejected: the CLI `init` and `sync` after a runner crash would still erase the work. That is the round 1 finding 1 pattern again.

#### Decision compatibility (no ESCALATE)

- Task 04 Decision `:118` defines the failed-slot guard and does not forbid guarding more. Round 1 widened it to unknown entries. This plan widens it to runner-stamped `working` / `review` slots, which Role 1.0 authorised through the reviewer's proposal "guard abandoned working slots before reset".
- Behaviour change Role 1.0 should know about:
  - After a SIGKILL, or after Ctrl-C or SIGTERM interrupts a worker that had written files, the resume halts with `SLOT_PRESERVED_FAILED` instead of resetting and retrying. The way out is `finalize-slot --resume-merge` or `sync --force-reset`.
  - Slots that hold no work are still reused automatically.
- Task 05 Decision `:132` (log `ctx["log_path"]`, reap on non-agy branches) and `:134` (failed status, kept `last_error`) are enforced on more paths. HLD `:50`, `:51` and `:168` and BDD DSPF-FR-05 and DSPF-ST-05 need no edit.
- No `.agents/quality/**` or `shared-contracts/` file, and no pre-epic test, needs editing.

#### Existing tests that pin touched behaviour (must stay green, unedited)

- **`tests/test_lifecycle_runner.py`:**
  - `TestLifecycleRunner_Integration::test_alr_ar_01`: stubbed timeout → 124 and `killpg` SIGTERM; the second `communicate` re-raises and drains nothing.
  - `TestLifecycleRunner_Integration::test_alr_hp_02`.
  - `TestLifecycleRunner_Integration::test_alr_st_01`: sequential path.
  - `test_tto_ar_01_parallel_pool_dispatch_and_path_only_prompts`: DAG merges; a failed clean slot is cleaned; an `idle` slot with an unmerged conflict commit still resets.
- **`skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`:** `test_sync_slot_working_and_review_statuses_preserve_uncommitted_changes`. An `idle` reset wipes untracked files.
- **`tests/test_trc_worker_pool_triage.py`:** `test_trc_fallback_without_state_envelope_and_persona_config`. A dirty `review` slot with no stamp resets.
- **`tests/test_dspf_pool_slug_and_observations_integration.py`:**
  - `test_sync_slot_fresh_working_reset_drops_stale_pass1_journal` (a CLI `working` restart resets);
  - `test_pool_init_refuses_while_a_failed_slot_holds_work`;
  - `test_sync_reset_refuses_dirty_slot_when_heartbeat_entry_is_unreadable`;
  - `test_pool_init_reclaims_metadata_only_ghost_slot_in_a_dirty_checkout` (the ghost branch runs before the worktree check);
  - `test_dspf_fr_04_slug_guard_failed_slot_guard_and_merge_failed_stderr`;
  - `test_dspf_edge_cases_crash_journal_resume_guards_and_audit_validation`.
- **`tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`:**
  - `test_dspf_st_05_model_dispatcher_empty_pool_agy_lock_log_path_and_tree_reap`: timeout reap and log; the drain ends at EOF after the reap;
  - `test_dspf_fr_05_failed_slot_status_preserves_last_error_and_dirty_worktree`;
  - `test_runner_resume_halts_before_init_when_failed_slot_heartbeat_is_unreadable`: the note still carries "simulated heartbeat read failure";
  - `test_runner_batch_marks_every_failed_slot_and_resume_keeps_the_second`;
  - `test_runner_merge_failure_marks_slot_failed_and_resume_keeps_its_commit`.
- **`tests/test_phase3_watchdog_se12_and_c7.py::test_c6_se12_ready_queue_slot_scheduling_avoids_wave_barrier_idle`:** `MagicMock` pool. Its `sync_slot` accepts `runner_pid`, and its predicate returns a non-`str`, which counts as not blocked.
- **Other pre-epic pool and runner suites:**
  - `tests/test_fpg_runner_personas.py`
  - `tests/test_lfwh_runner_worktree_and_release_integration.py::test_lfwh_ar_02_worktree_kit_path_isolation_agy_and_model_dispatcher`
  - `tests/test_plq_worker_pool_polyglot.py` (repeated reset of an unstamped dirty `working` slot; mounts survive)
  - `tests/test_v142_pool_and_rust_cache.py`
  - `tests/test_awso_worktree_gc_and_disk_guard.py`
  - `tests/test_phase1b_pool_and_envelopes.py`
  - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`
  - `tests/test_ohk_worktree_and_pool.py`

#### Test commands (scoped; no full suite)

**RED**, after adding the tests and before any production edit. Expect the failures listed above. The two Ctrl-C scheduler cases take about 30 s each before the fix.
```bash
python3 -m pytest -q --tb=short tests/test_dspf_pool_slug_and_observations_integration.py -k "runner_owned_working_slot or not_its_own_worktree or cache_mount_is_reusable"
python3 -m pytest -q --tb=short tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "worker_raises or ctrl_c or timeout_keeps or killed_mid_task or sequential_task_exception"
```
**GREEN, pool group** (no short deadlines):
```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_trc_worker_pool_triage.py tests/test_plq_worker_pool_polyglot.py tests/test_v142_pool_and_rust_cache.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_phase1b_pool_and_envelopes.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_ohk_worktree_and_pool.py
```
**GREEN, runner group.** These files have short deadlines, so run them alone with no other heavy work on the host:
- `test_dspf_runner_briefs_and_e2e_acceptance_integration.py`: 1 s dispatch timeouts, an 8 s drain bound, a 15 s Ctrl-C bound and the 1.5 s DSPF-ST-05 reap;
- `test_lifecycle_runner.py`: a 1 s timeout case;
- `test_phase3_watchdog_se12_and_c7.py`: a 2 s event wait.
```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py "tests/test_lfwh_runner_worktree_and_release_integration.py::test_lfwh_ar_02_worktree_kit_path_isolation_agy_and_model_dispatcher" "tests/test_phase3_watchdog_se12_and_c7.py::test_c6_se12_ready_queue_slot_scheduling_avoids_wave_barrier_idle"
```
**Lint and types:**
```bash
ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && ruff format --check tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent
```

#### Residual risks (checked, not changed; for Role 1.0)

1. **Descendants that outlive a CLI that exits on its own keep running** (success and non-zero rows, every path). Reaping after the root has been reaped needs a process-group seed in `_process_safety.terminate_process_tree`, a file neither plan owns. The gap predates the epic, and HLD Goal 1 scopes the reaper to teardown.
2. **A descendant that escaped the reaper** (double fork, own session) and holds the pipes keeps two daemon reader threads blocked in the streaming path until it exits. The wait itself is bounded, and the result holds everything read until then.
3. **Direct claude, codex and kiro dispatches have no mid-run disk watchdog.** HLD `:149` scopes `--min-free-disk` to `agy_dispatch`. The runner checks the disk budget before init and before each wave.
4. **Pooled agy under SIGTERM, SIGHUP, Ctrl-C or an internal exception** depends on X2 and X3 from the other plan. Without X3, Ctrl-C during a parallel agy wave waits for the agy timeout or idle limit before settling.
5. **A second interrupt during settlement, or a SIGKILL, abandons settlement.** The slots keep `runner_pid` and the resume judges them by git state. A worker's finished but unmerged commit then needs `finalize-slot --resume-merge` by hand.
6. **A thread-start failure while submitting a batch** leaves the outcomes of already-started workers unrecorded. The `runner_pid` stamp protects them.
7. **`finalize_slot` (`:2813`) and `triage_fix_slot` still run git** in a slot directory that is not its own worktree. Only resets are closed. The Orchestrator runs those commands on slots that `init` created.
8. **One upgrade window:** entries written by a runner from before this fix have no `runner_pid`, so their `working` status is still trusted.
9. **The manual orchestrator flow still trusts an unstamped `working` or `review` slot.** Two pre-epic tests pin this.
10. **Workers still share `self.state.last_error`** (round 1 residual 3). Settlement records every failed slot in slot order.

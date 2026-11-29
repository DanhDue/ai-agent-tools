# Fix Plan — Cross-Model Review / Gate 4 Round 1 (`apfs_worktree_storage_optimization`)

- **Base / HEAD**: `main` (`4b5cf2a8`) .. `epic/apfs_worktree_storage_optimization` (`639a82d9`; prior certified Gate 4 at `e67bc065`)
- **Failure**: `FAILED tests/test_fpg_agy_dispatch.py::test_run_on_pool_enforces_timeout_and_process_group_isolation[p1]` — `FileNotFoundError: ... pgid_p1.txt` at `tests/test_fpg_agy_dispatch.py:991`
- **Verdict**: `PLANNED` (no halt criteria; zero production-code regression; all four SE-30 fixes remain untouched)

## 1. Root-Cause Analysis (Evidence-Backed)

### 1.1 Proof that `8774dd8c` and `_isolate_launch_env` did NOT cause the failure

1. **Zero changed lines execute on the failing path**: `git diff e67bc065..639a82d9` modified only `scripts/_worktree_storage.py`, `scripts/worktree_gc.py`, `manage_worker_pool.py`, `verify_polyglot_registry.py`, test files under `tests/test_awso_*.py`, and epic docs. `scripts/agy_dispatch.py` was untouched.
2. **`_isolate_launch_env` returns `env` unchanged before `Popen` and outside the `0.5s` timeout window**:
   - `scripts/agy_dispatch.py:526-529` builds `launch_env` and calls `_isolate_launch_env(cwd_path, launch_env)` (`scripts/agy_dispatch.py:80-85`) before `_git_snapshot` (`L556`), `_execute_launch` (`L561`), `subprocess.Popen` (`L261`), and `proc.communicate(input=stdin_text, timeout=timeout_seconds)` (`L278`).
   - In `tests/test_fpg_agy_dispatch.py:901,905`, `repo = tmp_path / "repo"` contains only `.git/` and `README.md` (no `pyproject.toml` and no `.agents/quality/*.json`).
   - In `scripts/_worktree_storage.py:1911-1955` (`build_command_python_env` with default `command_projects=()`), `discover_subprojects(repo).python` (`L1045-1095`) is `()`, the `for raw_dir in command_projects:` loop (`L1928`, the only edited branch inside `build_command_python_env` in `8774dd8c`) runs 0 times, `default_python_project(repo)` (`L1098`) is `None`, and `L1953` returns `(env, "none")` verbatim.
   - Direct verification against the failing standalone fixture `/private/tmp/ag_tess/pytest-of-danhdueexoictif/pytest-306/test_run_on_pool_enforces_time0/repo` confirmed `iso == env` is `True`, `PATH` head is `.../bin`, `shutil.which("agy", path=iso["PATH"])` resolves to `.../bin/agy`, and zero subprocesses are spawned.
3. **Pre-existing failure BEFORE `8774dd8c`**: Gate 4 Run 1 on `e67bc065` (`build/quality/agent-tools-python/runs/20261129T130946Z-29391-c02a5f/test.log`, 20:09–20:19) failed with the identical failure mode on the only other `timeout_seconds=0.5` cold-`bin/agy` test in the repository: `tests/test_fpg_runner_personas.py:2378` (`test_model_dispatcher_pooled_dispatch_honors_timeout_seconds`, `FileNotFoundError: .../gc_pid.txt` after `rc == 124`, `elapsed < 1.5`, and `"Process timeout:" in err` all passed). Re-running `e67bc065` 10 minutes later (`runs/20261129T132852Z-40945-c85b45/test.log`, 20:28–20:39) passed (`1402 passed`).

### 1.2 Exact root cause: macOS first-exec `com.apple.provenance` cold-start latency (>0.5s) on newly written `#!/bin/sh` stubs

1. **Forensic state of standalone failure (`pytest-306/test_run_on_pool_enforces_time0`)**:
   - `timeout_p1.log` recorded `dispatch-profile: p1 (direct)`, `Process timeout: execution timed out after 0.5s`, `agy-profile=p1`, `agy-exit=124`; `tests/test_fpg_agy_dispatch.py:985-989` all passed before `L991` raised `FileNotFoundError`.
   - Neither `gc_pid_p1.txt` (line 3 of `bin/agy`) nor `pgid_p1.txt` (line 4 of `bin/agy`) was created.
   - Both `bin/agy` and `bin/zsh` carry the macOS `com.apple.provenance` extended attribute.
   - Subsecond timestamps show `bin/` accessed at `1795962702.255234` and `timeout_p1.log` created at `1795962702.811154` (delta `0.5559s` = `0.500s` timeout + one `0.05s` `_terminate_process_group` poll at `scripts/agy_dispatch.py:229`), while `bin/agy` `atime` did not advance until `1795962703.760653` (`+1.505s`, after pytest exited).
2. **Direct controlled timing measurement** on the untouched `pytest-306/.../bin/zsh` (`["zsh", "-ic", "typeset"]`, exiting immediately on `*typeset*` without writing files):
   - Cold first execution (`run 0`): **`0.5697s`** (exceeds `timeout_seconds=0.5` under host load avg `3.71–4.90`).
   - Warm second execution (`run 1`): **`0.0083s`**; third (`run 2`): **`0.0064s`**.
   - Fresh Python process on the same now-warm inode: `popen=0.0013s`, `comm=0.0033s`, **`total=0.0045s`** (126x faster).
3. **Why `[other]` passed while `[p1]` failed (including standalone)**:
   - For `[other]` (`host_profile="other"`), `via_ag_run=True` (`scripts/agy_dispatch.py:530-533`), so `_run_preflight` (`scripts/agy_dispatch.py:198-204`) executes `bin/zsh` cold **without any timeout**, absorbing macOS first-exec provenance assessment before `_execute_launch` (`L261-278`) runs `bin/zsh` warm in ~5–8 ms. (Note: `[other]`'s `elapsed < 1.5` at `tests/test_fpg_agy_dispatch.py:989` is still exposed if preflight cold-exec ever exceeds ~0.95s.)
   - For `[p1]` (`via_ag_run=False`, `scripts/agy_dispatch.py:552-554`) and `tests/test_fpg_runner_personas.py:2354` (`AGY_PROFILE="p1"`), no preflight executes `bin/agy`. Every pytest run creates a brand-new `tmp_path` directory and `bin/agy` inode tagged with `com.apple.provenance`, so even standalone runs hit the cold ~0.57s penalty inside the `0.5s` `proc.communicate` timeout and kill `/bin/sh` via `SIGTERM` before line 3 (`echo "$!" > gc_pid`) executes.

### 1.3 Why production code must NOT be altered

- `scripts/agy_dispatch.py` correctly isolates the child process group (`start_new_session=True`), enforces the exact requested `timeout_seconds`, terminates the process group on timeout, and releases the pool lease.
- Stretching `timeout_seconds` or pre-executing `agy` inside `scripts/agy_dispatch.py` would violate the timeout contract or double-invoke real CLI binaries in production.
- `scripts/_worktree_storage.py`, `scripts/worktree_gc.py`, `manage_worker_pool.py`, and `verify_polyglot_registry.py` have no defect here; all four SE-30 round-1 fixes remain untouched.

## 2. Minimal Fix Plan (Test-Fixture Warm-Up Only, Zero Weakened Assertions)

Warm each freshly written `#!/bin/sh` stub script once immediately after `chmod(0o755)` and before `t0 = time.monotonic()` / `timeout_seconds=0.5`, using a fast-exit `--test-warmup` argument on `bin/agy` (mirroring the existing `*typeset*` fast-exit in `bin/zsh`) so macOS caches the inode's first-exec provenance assessment before the 500 ms timer starts. Keep `timeout_seconds=0.5`, `elapsed < 1.5`, and every single assertion unchanged.

### File 1: `tests/test_fpg_agy_dispatch.py` (`L922-945`)

In `test_run_on_pool_enforces_timeout_and_process_group_isolation`:

1. Update `(bin_dir / "agy").write_text(...)` to add a fast-exit guard before `sleep 3 &`:
   ```python
    (bin_dir / "agy").write_text(
        f"""#!/bin/sh
case "$1" in
  --test-warmup) exit 0 ;;
esac
sleep 3 &
echo "$!" > {str(gc_pid_file)!r}
ps -o pid=,pgid= -p $$ > {str(pgid_file)!r}
wait
""",
        encoding="utf-8",
    )
   ```
2. Immediately after `(bin_dir / "zsh").chmod(0o755)` (before `hb_calls = 0` and `t0 = time.monotonic()`), warm both freshly written stubs:
   ```python
    # Warm both newly written stubs before starting the 0.5s timeout window so
    # macOS first-exec provenance assessment does not consume the timeout budget.
    subprocess.run(
        [str(bin_dir / "agy"), "--test-warmup"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [str(bin_dir / "zsh"), "-ic", "typeset"],
        check=True,
        capture_output=True,
    )
   ```
3. Leave `L946-1014` (`timeout_seconds=0.5`, `elapsed < 1.5`, `exit_code == 124`, `reason == "timeout"`, `pgid_file` / `gc_pid_file` assertions, lease release, heartbeat stop) completely unchanged.

### File 2: `tests/test_fpg_runner_personas.py` (`L2344-2353`)

In `test_model_dispatcher_pooled_dispatch_honors_timeout_seconds` (the sibling `timeout_seconds=0.5` cold-`bin/agy` test that failed identically in Gate 4 Run 1 at `e67bc065`):

1. Update `(bin_dir / "agy").write_text(...)` to add the identical fast-exit guard before `sleep 3 &`:
   ```python
    (bin_dir / "agy").write_text(
        f"""#!/bin/sh
case "$1" in
  --test-warmup) exit 0 ;;
esac
sleep 3 &
echo "$!" > {str(gc_pid_file)!r}
wait
""",
        encoding="utf-8",
    )
   ```
2. Immediately after `(bin_dir / "agy").chmod(0o755)` (before `t0 = time.monotonic()`), warm the stub:
   ```python
    # Warm the newly written stub before starting the 0.5s timeout window so
    # macOS first-exec provenance assessment does not consume the timeout budget.
    subprocess.run(
        [str(bin_dir / "agy"), "--test-warmup"],
        check=True,
        capture_output=True,
    )
   ```
3. Leave `L2354-2410` (`timeout_seconds=0.5`, `elapsed < 1.5`, `rc == 124`, `gc_pid_file` kill assertions) completely unchanged.

### Guardrails

- **Do NOT edit** `scripts/_worktree_storage.py`, `scripts/agy_dispatch.py`, `scripts/worktree_gc.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `shared-contracts/`, or any `.devtool/epic/` design/task artefact.
- Commit message (Rule 2, no trailers, no `git push`):
  ```text
  [APFS_WORKTREE_STORAGE_OPTIMIZATION] Warm timeout test stub scripts before timed dispatch

  - warm freshly written agy and zsh stub scripts in test_fpg_agy_dispatch before the 0.5s timeout window
  - warm freshly written agy stub script in test_fpg_runner_personas before the 0.5s timeout window
  ```

## 3. Tier 1 Verification Commands

Run all commands from the epic worktree root:

```bash
# 1. Failing node 5 consecutive times alone (each iteration gets a fresh tmp_path inode)
for i in 1 2 3 4 5; do
  python3 -m pytest -q --tb=short "tests/test_fpg_agy_dispatch.py::test_run_on_pool_enforces_timeout_and_process_group_isolation[p1]" || exit 1
done

# 2. Sibling 0.5s timeout node 5 consecutive times alone
for i in 1 2 3 4 5; do
  python3 -m pytest -q --tb=short tests/test_fpg_runner_personas.py::test_model_dispatcher_pooled_dispatch_honors_timeout_seconds || exit 1
done

# 3. Scoped dispatch, quota, env-isolation, and storage-engine suites (verifies SE-30 intact)
python3 -m pytest -q --tb=short \
  tests/test_fpg_agy_dispatch.py \
  tests/test_fpg_dispatch_and_quota.py \
  tests/test_awso_subprocess_env_isolation.py \
  tests/test_awso_storage_engine.py

# 4. Formatting, lint, and strict typing on changed files
ruff format --check tests/test_fpg_agy_dispatch.py tests/test_fpg_runner_personas.py
ruff check tests/test_fpg_agy_dispatch.py tests/test_fpg_runner_personas.py
mypy --strict tests/test_fpg_agy_dispatch.py tests/test_fpg_runner_personas.py

# 5. Confirm only the two test files changed since 639a82d9 (SE-30 production files untouched)
git diff --stat 639a82d9..HEAD
```

---
id: "task_03_host_pressure_oom_guard_and_bench_slot"
status: "done"
priority: "high"
assignee: null
epic: "quality_gate_cache_coverage_and_host_load"
dueDate: null
created: "2026-12-18T10:45:00+07:00"
modified: "2026-12-18T05:53:24Z"
completedAt: "2026-12-18T05:53:24Z"
labels: ["concurrency", "architecture", "feature"]
order: "a03"
review_tier: "full"
---

# Task 03: Add Memory-Pressure Top-RSS Diagnostics, Two-Tier OOM-Guard SIGKILL Classifier, run_bench Heavy Slot, and Harness Race Fixes

Epic: [quality_gate_cache_coverage_and_host_load](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)

## Requirement Analysis

Standing macOS memory-pressure blocks currently raise `HostBusyError` without naming top-RSS culprit processes or distinguishing `memory_pressure` from `load_ratio` (`Obs 2240`); userland `com.d3nexus.oom-guard` `rule_b_critical` low-swap-disk `SIGKILL` kills lack a deterministic correlation classifier (`Obs 2440`; `LCD-2`); `scripts/host_tuning.py:run_bench` executes benchmarks without holding a host heavy slot (`Obs 2241`); `FakeOllama.Handler.do_POST` in `test_local_review.py` flushes `Content-Length` responses before appending `fake.requests` (`Obs 2441`); and `_snapshot_directory` in `tests/test_kfhm_charter_mobile_globs_integration.py` races `.devtool/state/quality_active.json` heartbeats (`Obs 2442`):

1. **Top-RSS memory-pressure diagnostics (`_host_heavy_semaphore.py`, `Obs 2240`)**: Add `sample_top_rss_processes(limit=5)` (`ps -axo pid=,rss=,comm=`), add `kind: str = "load_ratio"` and `top_rss: tuple[str, ...] = ()` to `HostBusyError` (preserving 2-arg positional calls), and attach `[top RSS: ...]` + `kind="memory_pressure"` when `wait_for_host_capacity()` blocks on `memory_level`.
2. **Strict two-tier OOM-guard & low-swap-disk `SIGKILL` classifier (`_host_heavy_semaphore.py`, `Obs 2440`; `LCD-2`)**: Add `classify_host_pressure_sigkill()` and `preflight_low_swap_disk()` requiring `returncode in (-9, 137)` **or** `_STRICT_SIGKILL_CRASH_RE` (OS/compiler/runner signal-9 termination lines — never bare `"SIGKILL"` in `rc=1` Python assertion tracebacks), correlating against `os.statvfs(repo_root)` and trailing `64 KiB` of `D3NEXUS_OOM_GUARD_LOG` / `~/Library/Logs/d3nexus-oom-guard.jsonl` to return `host_low_swap_disk` or `host_oom_guard_kill`.
3. **Benchmark heavy slot & harness race fixes (`Obs 2241, 2441, 2442`)**: Hold `acquire_heavy_capability_slot` inside `scripts/host_tuning.py:run_bench` (`L412-L460` ONLY — do NOT edit `L1-L411` where concurrent `Sub-Epic C1b` works) and export `D3NEXUS_HEAVY_SLOT_HELD_DIR` to children; record `fake.requests.append(...)` before `self.reply(...)` in non-streaming branches of `FakeOllama.Handler.do_POST` (`test_local_review.py:62-84`); and exclude `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` in `test_kfhm_charter_mobile_globs_integration._snapshot_directory` (`L171-L183`).

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `scripts/host_tuning.py`
- `skills/dev-implementation/resources/scripts/test_local_review.py` (amend) — QGCCH-FR-03 record `fake.requests.append` before `self.reply` in non-streaming `FakeOllama.Handler.do_POST` branches at L62-L84 to eliminate socket happens-before `IndexError` race
- `tests/test_kfhm_charter_mobile_globs_integration.py` (amend) — QGCCH-FR-03 exclude ambient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` telemetry files in `_snapshot_directory` at L171-L183
- `tests/test_ghc_load_gate.py` (amend) — QGCCH-HP-04 allow `[top RSS: ...]` suffix (or mock `sample_top_rss_processes`) on memory-pressure `HostBusyError.reason` in `test_ghc_ec_01_busy_for_whole_budget_raises` at L102-L125
- `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md`
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md`
- `scripts/macos_oom_guard.py`
- `tests/test_hwt_wait_telemetry.py`
- `tests/test_htr_host_tuning.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Restricting log-based `SIGKILL` detection when `returncode not in (-9, 137)` to `_STRICT_SIGKILL_CRASH_RE` (`LCD-2`) ensures pytest assertion failures that print `assert sig == signal.SIGKILL` (`returncode == 1`) never trigger the low-disk `BLOCKED` fallback, while Cargo `exit 101` (`(signal: 9, SIGKILL: kill)`) and direct `-9`/`137` kills are accurately correlated.
- Keep edits in `scripts/host_tuning.py` strictly confined to `run_bench()` (`L412-L460`) and do not run `ruff format` on `scripts/host_tuning.py` so lines `1-411` remain byte-for-byte untouched for sibling `Sub-Epic C1b`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`528` lines): `HostBusyError` (`L62-L73`), `host_busy_reason` (`L261-L271`), `wait_for_host_capacity` (`L282-L327`), and new `sample_top_rss_processes`, `_STRICT_SIGKILL_LINE_RE`, `classify_host_pressure_sigkill`, and `preflight_low_swap_disk`.
  - `scripts/host_tuning.py` (`577` lines): `run_bench` (`L412-L460` strictly).
  - `skills/dev-implementation/resources/scripts/test_local_review.py` (`692` lines): `FakeOllama.Handler.do_POST` (`L62-L84`).
  - `tests/test_kfhm_charter_mobile_globs_integration.py` (`465` lines): `_snapshot_directory` (`L171-L183`).
  - `tests/test_ghc_load_gate.py` (`382` lines): `test_ghc_ec_01_busy_for_whole_budget_raises` (`L102-L125`).
- **Downstream Callers**: `tests/test_ghc_load_gate.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_htr_host_tuning.py`, `skills/dev-implementation/resources/scripts/test_local_review.py`, `tests/test_kfhm_charter_mobile_globs_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `sample_top_rss_processes`, `classify_host_pressure_sigkill`, `preflight_low_swap_disk`, and `host_tuning.run_bench` heavy-slot acquisition.

### BDD SCENARIOS

Covers: QGCCH-HP-04, QGCCH-EC-04, QGCCH-ST-02, QGCCH-AR-02, QGCCH-FR-03

```gherkin
Scenario: [QGCCH-HP-04] [Tier C - Integration] Memory-pressure HostBusyError attaches sorted top-5 RSS process diagnostics while load_ratio preserves lightweight busy reasons
Given mocked host memory pressure at level 2 against a gate threshold of 2 and a deterministic "ps -axo pid=,rss=,comm=" table containing 7 processes whose top RSS entries are "node" (pid 410, 2048000 KiB) and "rust-analyzer" (pid 512, 1024000 KiB)
When "_host_heavy_semaphore.wait_for_host_capacity()" exhausts a 0s wait budget on memory pressure, and separately exhausts a 0s wait budget on "load_ratio" (load 16.0 on 8 CPUs, memory gate 0)
Then the memory-pressure run raises "HostBusyError" with "kind" equal to "memory_pressure", "top_rss[0]" equal to "node(pid=410, 2000MB)", and "reason" containing "[top RSS: node(pid=410, 2000MB), rust-analyzer(pid=512, 1000MB)"
And the load-ratio run raises "HostBusyError" with "kind" equal to "load_ratio" and "top_rss" equal to "()"

Scenario: [QGCCH-EC-04] [Tier C - Integration] Two-tier SIGKILL classifier never masks rc=1 assertion tracebacks quoting signal-9 signatures on a < 10 GiB host and ignores concurrent unrelated-PID rule_b_critical entries
Given simulated low free disk (`8.5 GiB` via `statvfs`) with active swap (`swap_used_gb = 3.2 GiB`) alongside a `d3nexus-oom-guard.jsonl` file containing a concurrent `kill_rule_b` (`rule: "rule_b_critical"`, `pid: 9999`, `pgid: 9999`, `killed_pids: [9999]`, `command: "cargo test"`) entry with no PID/PGID or `repo_root` match to `child_pid=4242`
When "_host_heavy_semaphore.classify_host_pressure_sigkill()" evaluates (a) a failed pytest run (`returncode=1`, `child_pid=4242`) whose traceback prints both `AssertionError: assert sig == signal.SIGKILL` and `E AssertionError: expected (signal: 9, SIGKILL: kill) in stderr` on that 8.5 GiB host, and (b) `returncode=-9` (`child_pid=4242`) on a healthy 40.0 GiB free-disk host while the concurrent unrelated `pid=9999` `"cargo test"` `rule_b_critical` entry sits within `+-1s`
Then case (a) returns None so both bare and quoted-signature assertion failures stay a product "FAIL" (never "BLOCKED")
And case (b) returns None so a concurrent unrelated-victim `rule_b_critical` kill on a healthy disk host never misclassifies `child_pid=4242` as "BLOCKED"

Scenario: [QGCCH-ST-02] [Tier C - Integration] classify_host_pressure_sigkill transitions genuine signal-9 and Cargo SIGKILL exits under OOM-guard rule_b_critical or low swap disk to host_low_swap_disk
Given a temporary OOM-guard audit log containing a `kill_rule_b` (`rule: "rule_b_critical"`, `swap_free_gb: 9.4`) entry matching child PID 4242 and repo path within `+-5s`
When "_host_heavy_semaphore.classify_host_pressure_sigkill()" evaluates (1) `returncode=-9` matching PID 4242, (2) Cargo `returncode=101` with stderr `"error: could not compile demo (signal: 9, SIGKILL: kill)"` on an auditless `9.8 GiB` free-disk host with `swap_used_gb=2.5`, and (3) `returncode=137` matching a `kill_tier1` RAM entry on a `40.0 GiB` free-disk host
Then cases (1) and (2) return `code == "host_low_swap_disk"` with cleanup guidance mentioning `d3nexus worktree-gc` and `target/debug/incremental`
And case (3) returns `code == "host_oom_guard_kill"` naming the OOM-guard rule

Scenario: [QGCCH-AR-02] [Tier C - Integration] scripts/host_tuning.py run_bench holds a host heavy capability slot across benchmark rounds and exports D3NEXUS_HEAVY_SLOT_HELD_DIR to children
Given `D3NEXUS_LOCK_DIR` pointing to `tmp_path / "locks"` with `D3NEXUS_HEAVY_QUALITY_SLOTS=1` and a custom `runner` callback passed to `scripts/host_tuning.py:run_bench`
When `host_tuning.run_bench(..., runner=probe_runner)` executes two benchmark candidates while `probe_runner` inspects the JSON lock metadata inside `heavy_quality_slot_1.lock` in `D3NEXUS_LOCK_DIR` and `env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR")`
Then `heavy_quality_slot_1.lock` holds valid JSON metadata with `provider_id == "host_tuning"` and `capability == "bench"` throughout every `probe_runner` call (and `run_bench` also works cleanly when `slot_count == 0` yields `slot_idx is None`), `D3NEXUS_HEAVY_SLOT_HELD_DIR` equals `str((tmp_path / "locks").resolve())` in `env`, and the slot lock is released cleanly when `run_bench` returns

Scenario: [QGCCH-FR-03] [Tier C - Integration] FakeOllama records non-streaming requests before Content-Length flush under 100-iteration concurrency and _snapshot_directory ignores transient quality_active heartbeats
Given `FakeOllama` from `skills/dev-implementation/resources/scripts/test_local_review.py` serving 100 rapid `local_review.probe()` requests alongside streaming timeout probes, and `_snapshot_directory` from `tests/test_kfhm_charter_mobile_globs_integration.py` snapshotting a state directory while a background writer mutates `quality_active.json`, `.quality_active.lock`, `worker.lock`, `atomic.tmp`, and `.tmp-state`
When the 100 `local_review.probe()` calls immediately index `fake.requests[-1]` upon return and `_snapshot_directory` compares pre- and post-heartbeat snapshots
Then all 100 `probe()` iterations find `fake.requests` already populated with zero `IndexError` failures (and `TestLocalReview` passes completely)
And `_snapshot_directory` produces identical pre- and post-snapshots while still detecting any mutation to non-excluded state files (such as `active_epic.md`)
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py::test_qgcch_hp_04_memory_pressure_host_busy_attaches_top_rss_diagnostics` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ghc_load_gate.py tests/test_hwt_wait_telemetry.py tests/test_htr_host_tuning.py skills/dev-implementation/resources/scripts/test_local_review.py tests/test_kfhm_charter_mobile_globs_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/_host_heavy_semaphore.py scripts/host_tuning.py skills/dev-implementation/resources/scripts/test_local_review.py tests/test_kfhm_charter_mobile_globs_integration.py tests/test_ghc_load_gate.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py && ruff format --check tests/test_kfhm_charter_mobile_globs_integration.py tests/test_ghc_load_gate.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py && mypy skills/quality_check/resources/scripts/_host_heavy_semaphore.py scripts/host_tuning.py skills/dev-implementation/resources/scripts/test_local_review.py tests/test_kfhm_charter_mobile_globs_integration.py tests/test_ghc_load_gate.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qgcch-task-03.xml tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py` | exit 0; results build/test-results/qgcch-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `LCD-2`)**:
  - Add `sample_top_rss_processes(limit: int = 5) -> list[str]` running `ps -axo pid=,rss=,comm=` (`timeout=2.0`, `check=False`), sorting descending by integer KiB RSS, and formatting `f"{Path(comm).name}(pid={pid}, {rss_kib // 1024}MB)"` (returning `[]` on any `OSError`/`SubprocessError`).
  - Extend `HostBusyError.__init__(self, reason: str, waited_seconds: float, *, kind: str = "load_ratio", top_rss: Sequence[str] = ())` storing `self.kind = kind` and `self.top_rss = tuple(top_rss)`. When `wait_for_host_capacity()` exhausts its wait budget on `level >= gate.memory_level`, sample top RSS once, append ` [top RSS: ...]` to `reason`, and raise `HostBusyError(..., kind="memory_pressure", top_rss=top)`.
  - Define valid Python line-anchored `_STRICT_SIGKILL_LINE_RE = re.compile(r'^(?!\s*(?:E\s+|>\s+|assert\b|AssertionError\b|File\s+"))' r'(?:error:\s+could not compile\b.*\(signal:\s*9,\s*SIGKILL:\s*kill\)|(?:Caused by:\s*)?process didn\'t exit successfully:.*\(signal:\s*9,\s*SIGKILL:\s*kill\)|Killed:\s*9\b|(?:clang|swift|swiftc|rustc|ld|cc|c\+\+|xcodebuild)[^:\n]*:\s*(?:error:\s*)?.*\b(?:crashed|terminated) (?:with|by) signal 9\b|Compile terminated by signal 9\b)$')` and helper `_has_strict_sigkill_crash_line(log_text: str) -> bool` checking `any(_STRICT_SIGKILL_LINE_RE.match(ln.strip()) for ln in log_text.splitlines())` (valid regex syntax with zero mid-pattern global flags, rejecting Python assertion/traceback lines even when they quote `(signal: 9, SIGKILL: kill)`).
  - Add `classify_host_pressure_sigkill(*, returncode: int, log_text: str, repo_root: Path, started_epoch: float, finished_epoch: float, child_pid: int | None = None, child_pgid: int | None = None, command: Sequence[str] = (), env: Mapping[str, str] | None = None) -> dict[str, Any] | None`:
    - Return `None` immediately unless `returncode in (-9, 137)` or `_has_strict_sigkill_crash_line(log_text)`.
    - Measure `free_gib` via `os.statvfs(repo_root)` (`D3NEXUS_SIMULATE_FREE_DISK_GB` optional test hook) and `swap_used_gb` via `sysctl vm.swapusage` on `darwin` (`D3NEXUS_SIMULATE_SWAP_USED_GB` optional test hook).
    - Tail up to `65536` bytes of `Path(eff_env.get("D3NEXUS_OOM_GUARD_LOG") or (Path(eff_env.get("REAL_HOME") or Path.home()) / "Library/Logs/d3nexus-oom-guard.jsonl"))`, filtering `event_kind.startswith("kill_")` entries with ISO-8601 `timestamp` in `[started_epoch - 5.0, finished_epoch + 5.0]`, and requiring **positive victim or repository identity** (`macos_oom_guard.py:884-890` omits `cwd`): a record matches if and only if (a) `{p for p in (child_pid, child_pgid) if p is not None}` intersects `{rec.get("pid"), rec.get("ppid"), rec.get("pgid"), *(rec.get("killed_pids") or [])}`, or (b) `str(repo_root)` or `str(repo_root.resolve())` is a path-boundary substring of `str(rec.get("command") or "")` (never matching by time window alone or by generic executable tokens).
    - Return `{"code": "host_low_swap_disk", "free_disk_gib": round(free_gib, 2), "oom_rule": ..., "message": "... run `d3nexus worktree-gc` or prune `target/debug/incremental` ..."}` when a positively matched record has `rule == "rule_b_critical"` / `swap_free_gb < 15.0` / `free_gib < 15.0` **or** on the auditless fallback (`free_gib < 12.0` and `swap_used_gb >= 1.0`); return `{"code": "host_oom_guard_kill", ...}` when a positively matched record killed on RAM pressure with `free_gib >= 15.0`; else return `None`.
  - Add `preflight_low_swap_disk(repo_root: Path, env: Mapping[str, str] | None = None) -> dict[str, Any] | None` returning `{"code": "host_low_swap_disk", ...}` when `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` threshold is breached.
- **Source (`scripts/host_tuning.py:412-460`, `test_local_review.py:62-84`, `test_kfhm_charter_mobile_globs_integration.py:171-183`)**:
  - Inside `run_bench()` (`scripts/host_tuning.py:412-460` ONLY), dynamically load `_host_heavy_semaphore`, resolve `lock_dir = resolve_lock_dir()` and `slot_count = resolve_heavy_slot_count(lock_dir=lock_dir)`, wrap the benchmark rounds in `with acquire_heavy_capability_slot(slot_count=slot_count, lock_dir=lock_dir, provider_id="host_tuning", capability="bench", repo_root=cwd) as slot_idx:` (`acquire_heavy_capability_slot` yields `int | None` and writes JSON metadata into `heavy_quality_slot_<slot_idx>.lock`), and inject `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(lock_dir.resolve())` into each child `env` when `slot_idx is not None`.
  - In `FakeOllama.Handler.do_POST` (`test_local_review.py:62-84`), append `(self.path, body, started, time.monotonic())` to `fake.requests` (the enclosing `FakeOllama` closure variable `fake`, NOT `self.fake.requests`) *before* `self.reply(...)` in `/api/show`, `status != 200`, and non-streaming `else` branches, and immediately after `self.stream(...)` in the streaming branch.
  - In `_snapshot_directory` (`test_kfhm_charter_mobile_globs_integration.py:171-183`), skip filenames matching `{"quality_active.json", ".quality_active.lock"}` or `name.endswith((".lock", ".tmp"))` or `name.startswith(".tmp-")` and ignore `FileNotFoundError` during iteration.
- **Source (`tests/test_ghc_load_gate.py`, `L102-L125`)**:
  - In `test_ghc_ec_01_busy_for_whole_budget_raises()`, keep exact `caught.value.reason == expected` equality on the `load_ratio` case while updating the memory-pressure cases (`memory >= 2`) for `[top RSS: ...]` compatibility (`caught.value.reason.startswith(expected)` or a deterministic `sample_top_rss_processes` stub), leaving all other assertions in `tests/test_ghc_load_gate.py` unchanged.

## Definition of Done

- [x] `HostBusyError` and `wait_for_host_capacity()` attach `kind="memory_pressure"` and top-5 RSS diagnostics on memory blocks while preserving `load_ratio` behaviour (V2, V3) — exit 0, 25 passed (V2), 124 passed (V3)
- [x] `classify_host_pressure_sigkill()` correlates signal-9 / Cargo `SIGKILL` terminations with `d3nexus-oom-guard.jsonl` and low swap disk (`host_low_swap_disk` / `host_oom_guard_kill`) without masking `rc=1` assertion failures containing `"SIGKILL"` (V2) — exit 0, 25 passed
- [x] `scripts/host_tuning.py:run_bench` (`L412-L460`) holds a host heavy capability slot and passes `D3NEXUS_HEAVY_SLOT_HELD_DIR` to children (V2, V3) — exit 0, 25 passed (V2), 124 passed (V3)
- [x] `FakeOllama.Handler.do_POST` and `test_kfhm_charter_mobile_globs_integration._snapshot_directory` pass concurrency and heartbeat-race tests cleanly (V2, V3) — exit 0, 25 passed (V2), 124 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across Allowed files (V4) — exit 0, 6 files clean
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qgcch-task-03.xml` (V5) — exit 0, 25 passed, 5/5 BDD covered

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [quality_gate_cache_coverage_and_host_load.md](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)
- Rollback: Revert `_host_heavy_semaphore.py`, `scripts/host_tuning.py`, `test_local_review.py`, `tests/test_kfhm_charter_mobile_globs_integration.py`, and `tests/test_ghc_load_gate.py`; delete `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`.

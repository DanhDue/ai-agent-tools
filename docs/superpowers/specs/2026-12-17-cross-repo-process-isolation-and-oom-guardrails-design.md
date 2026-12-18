# Cross-Repo Process-Group Isolation and macOS Host OOM Guardrails Design

- **Date**: 2026-12-17
- **PIC**: trananh
- **Scope**: Selective cross-ecosystem propagation of bounded test/build concurrency, POSIX process-group (`PGID`) isolation, global `PreToolUse` command guards, and centralized macOS userland OOM protection across `ai-agent-tools`, `lyrics-sync`, `nexus`, `android_digital_wallet`, and `ios_digital_wallet` (resolving observation `id: 2436`)
- **Status**: Done (2026-12-17)

## Table of Contents

- [Context and Architectural Principles](#context-and-architectural-principles)
- [Evaluated Approaches and Trade-Offs](#evaluated-approaches-and-trade-offs)
- [Cross-Repository File Impact Matrix](#cross-repository-file-impact-matrix)
- [Generic Safe Command Runner CLI Contract](#generic-safe-command-runner-cli-contract)
- [Global PreToolUse Command Guard Specification](#global-pretooluse-command-guard-specification)
- [Centralized Layer 4 macOS OOM Guard Matrix](#centralized-layer-4-macos-oom-guard-matrix)
- [Per-Repository Adaptation Plan](#per-repository-adaptation-plan)
- [Phased Rollout and Verification Strategy](#phased-rollout-and-verification-strategy)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Context and Architectural Principles

On a 64 GB Apple Silicon Mac mini (M4 Pro) running concurrent multi-worktree agent sessions across `D3Nexus`, `lyrics-sync`, `nexus`, and `ai-agent-tools`, unbounded worker defaults, orphaned child processes escaping to `PPID = 1`, and macOS XNU `/System/Volumes/VM` swap exhaustion previously caused three consecutive 91-second hardware watchdog kernel panics (`panic-full-2026-12-17-*`) alongside repeated Jetsam kills on `python3.12` (`19.54 GB` across 11 processes) and `pyrefly` (`14.56 GB` across 3 processes).

While `D3Nexus` (`b92ce1c6`) validated the four-layer defense for its Node, Playwright, Rust, and Python workloads, the remaining repositories still carry concrete exposure points confirmed during live inspection:

1. **`lyrics-sync`**: `.agents/quality/python-quality.json` passes `--workers 8` to `scripts/run_python_tests.py` and `scripts/run_python_coverage.py` (whose CLI default is `--workers="auto"`), executing `subprocess.run(...)` without `start_new_session=True`, `os.killpg`, or XNU pre-flight memory checks. Similarly, `scripts/run_web_unit_tests.py` runs `node --test` via bare `subprocess.run(..., timeout=args.timeout)` without `--test-concurrency` or `PGID` cleanup.
2. **`nexus` (Flutter / Dart)**: `scripts/run_flutter_tests.py` scales `_adaptive_concurrency()` up to `--concurrency=8` per target across `DEFAULT_JOBS = 4` (`DEFAULT_ISOLATE_BUDGET = 12`) without cross-repo `flock` slot coordination or an XNU pre-flight memory/swap gate.
3. **`android_digital_wallet` (Kotlin / Gradle)**: `gradle.properties` sets `org.gradle.jvmargs=-Xmx4096m` and `org.gradle.parallel=true` without `org.gradle.workers.max`, `org.gradle.daemon.idletimeout`, or `kotlin.daemon.jvmargs` / `autoshutdownIdleSeconds`, allowing 3-4 worktrees to hold multiple `4+ GB` Gradle and Kotlin compile daemons resident for Gradle's default 3-hour idle window (`20+ GB` aggregate).
4. **`ios_digital_wallet` (Swift / Xcode)**: `scripts/run_host_tests_cached.py` invokes `subprocess.run(["swift", "test", ...])` without a wall-clock timeout or `PGID` teardown, and `scripts/acceptance_check.sh` invokes `xcodebuild test` without `-parallel-testing-worker-count` or `-maximum-concurrent-test-simulator-destinations` caps, risking multi-simulator cloning storms.

### Mandatory Architectural Invariants

Instead of copy-pasting four standalone scripts into every repository, all agent-executed test, coverage, and quality workflows across the ecosystem obey three non-negotiable invariants:

1. **No Unbounded Defaults**: Infinite timeouts (`0` or `none`) and full-core worker fan-out (`--test-concurrency=0`, `pytest -n auto` / `-n logical`, unbounded Playwright `--workers`, `flutter test` > 4 isolates, Gradle > 4 workers, or unconstrained `xcodebuild test` simulator clones) are prohibited across manifests, scripts, and ad-hoc agent commands.
2. **Process-Group Isolation (`PGID`)**: Every quality or test wrapper that spawns child processes executes them in a dedicated POSIX session (`start_new_session=True`) and terminates the entire process group via `os.killpg(pgid, signal.SIGKILL)` on timeout, RSS cap breach, parent signal (`SIGINT`, `SIGTERM`, `SIGHUP`), and unconditionally inside `finally:` so zero grandchildren ever re-parent to `launchd` (`PPID = 1`).
3. **Single Source of Truth for Layer 4**: No repository maintains its own host OOM daemon. `ai-agent-tools/scripts/macos_oom_guard.py` (`d3nexus oom-guard`) is the single centralized circuit breaker governing all six stacks on macOS.

## Evaluated Approaches and Trade-Offs

1. **Approach A (Selected) — Centralized `ai-agent-tools` Safe Runner, Global `PreToolUse` Guard, Single Layer 4 Daemon, and Surgical Stack-Native Repo Wiring**:
   - Generalize `run_safe_node_test.py` into `ai-agent-tools/scripts/safe_command_runner.py` (`d3nexus safe-run`) sharing a host-wide `fcntl.flock` slot pool, enforce multi-stack command bounds in `ai-agent-tools` plugin `PreToolUse` hooks, extend `ai-agent-tools/scripts/macos_oom_guard.py` once for Dart/Flutter/Swift/Clang/Gradle/Kotlin processes, and apply minimal stack-native bounds (`gradle.properties`, `xcodebuild` flags, `pytest` / `flutter` runner `PGID` wiring) in satellite repositories.
   - *Pros*: Zero four-layer duplication; protects ad-hoc agent CLI calls even in unconfigured checkouts; respects every repository's `load_bearing_paths` constraints.
   - *Cons*: Requires careful idempotency when a repo such as `D3Nexus` already defines a local `.agents/hooks.json` wrapper.
2. **Approach B — Replicate Standalone Runner, Hook, and OOM Scripts into Each Repository**:
   - Copy `run_safe_*.py`, `.agents/hooks.json`, and `macos_oom_guard.py` into `lyrics-sync`, `nexus`, `android_digital_wallet`, and `ios_digital_wallet`.
   - *Rejected*: Violates Single Source of Truth, fragments `/tmp` lock pools across repos, and creates 5x drift whenever XNU thresholds or Protected Deny-Kill rules evolve.
3. **Approach C (Out-of-the-Box) — Shell-Wrapper Shadow Binaries in `PATH` (`~/.d3nexus/shims/{node,pytest,flutter,xcodebuild,gradlew}`)**:
   - Prepend shim executables ahead of `/opt/homebrew/bin` that intercept raw tool invocations globally.
   - *Rejected*: Breaks IDE language-server inspection, confuses `uv` / `fvm` / `mise` binary resolution, and risks mutating interactive user terminals outside agent control (violating `CRITICAL_RULES.md` Rule 9).

```mermaid
flowchart TD
    Agent["Agent or Developer CLI Across Any Repo"] --> Guard["Global Plugin PreToolUse Hook (hooks/pre_tool_command_guard.py)"]
    Guard -->|"Unbounded timeout=0 or excessive workers"| Deny["Hard Deny with Remediation Command"]
    Guard -->|"Already wrapped (D3Nexus local runner or d3nexus safe-run)"| AllowIdem["Idempotent Fast Allow (Zero Double-Wrap)"]
    Guard -->|"Raw node --test / playwright / pytest / flutter test / xcodebuild test / gradlew test"| SafeRun["d3nexus safe-run (scripts/safe_command_runner.py)"]
    SafeRun --> Preflight{"XNU Pre-Flight (memorystatus >= 10% and No Low Disk Under Pressure)?"}
    Preflight -->|"No"| Exit75["Fast-Fail Exit 75 (EX_TEMPFAIL)"]
    Preflight -->|"Yes"| Flock["Host-Wide flock Pool (/tmp/d3nexus-test-slots-UID, 8 Slots)"]
    Flock --> PGID["Isolated PGID (start_new_session=True + Adaptive RSS Cap + finally killpg SIGKILL)"]
    OOM["Centralized Layer 4: scripts/macos_oom_guard.py (Single Host LaunchAgent)"] -.->|"Rule A Velocity/Ceiling & Rule B Tier 1 -> 2 -> 3a -> 3b"| PGID
```

## Cross-Repository File Impact Matrix

No repository outside `ai-agent-tools` is modified prior to Gate 1 sign-off. Every planned touchpoint across Phases 1 through 3 is enumerated below:

| Phase | Repository | File Path | Action | Responsibility |
| --- | --- | --- | --- | --- |
| **Phase 1** | `ai-agent-tools` | `scripts/safe_command_runner.py` | Create | Generic cross-stack `PGID` sandbox, XNU pre-flight (`Exit 75`), shared 8-slot `flock` governor, adaptive `0.5s -> 0.2s` `PGID` RSS cap, and stack flag normalizers |
| **Phase 1** | `ai-agent-tools` | `skills/web-quality-check/resources/scripts/run_safe_node_test.py` | Create | Shared Node test runner entrypoint delegating to `safe_command_runner.py --profile node` (TS + `.js`/`.mjs` auto-detection and `--test-reporter-destination` LCOV `stdout` purity) |
| **Phase 1** | `ai-agent-tools` | `skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py` | Create | Shift-left static check for enumerable cyclic DOM mocks (`HLT-DOM-MOCK-ENUM`) and ungrouped `subprocess.run(..., timeout=...)` calls inside test/quality runner scripts invoking heavy multi-process test/build commands or `shell=True` (`HLT-SUBPROC-PGID`) |
| **Phase 1** | `ai-agent-tools` | `hooks/pre_tool_command_guard.py` | Create | Multi-stack `PreToolUse` validator and idempotent command rewriter supporting Antigravity camelCase protojson and Claude Code `Bash` hook schemas |
| **Phase 1** | `ai-agent-tools` | `hooks.json` & `hooks/hooks.json` | Edit | Register `PreToolUse` command guard at plugin root (Antigravity) and Claude plugin manifest |
| **Phase 1** | `ai-agent-tools` | `scripts/_process_safety.py` & `scripts/macos_oom_guard.py` | Edit / Create | Centralize Layer 4 macOS OOM guard, extend Tier 2 (`dart`, `flutter_tester`, `swift-frontend`, `clang`) and Tier 3b (`java` `GradleDaemon` / `KotlinCompileDaemon`), and carve out Xcode CLI compilers from `/Applications/*.app/` GUI protection |
| **Phase 1** | `ai-agent-tools` | `bin/d3nexus` | Edit | Register `safe-run` and `oom-guard` CLI subcommands |
| **Phase 1** | `ai-agent-tools` | `skills/{web,python,flutter,android,ios}-quality-check/SKILL.md`, `skills/code-health-audit/SKILL.md`, `skills/test-driven-development/SKILL.md`, `skills/subagent-driven-development/{SKILL.md,implementer-prompt.md}`, `skills/setup_quality_check/resources/{scripts/scaffold_quality_manifest.py,templates/web-quality.template.json}` | Edit | Codify bounded concurrency, `PGID` teardown, non-enumerable mock graph rules, and scaffold defaults (keeping `subagent-driven-development/SKILL.md <= 20,480` bytes) |
| **Phase 1** | `ai-agent-tools` | `.agents/quality/python-quality.json`, `scripts/verify.sh`, `tests/test_cross_repo_oom_guardrails.py`, `skill-observations/observation-log/2436-*.md` | Edit / Create | Wire `ruff`, `mypy`, `verify.sh` hook smoke + unit/integration suites, and close observation `id: 2436` |
| **Phase 2** | `lyrics-sync` | `scripts/run_python_tests.py` | Edit | Enforce XNU pre-flight check, shared `flock` slot lease (`1..4` workers max), `start_new_session=True`, wall-clock timeout, and `finally: os.killpg(pgid, SIGKILL)` |
| **Phase 2** | `lyrics-sync` | `scripts/run_python_coverage.py` | Edit | Replace `--workers="auto"` default with `"4"` (clamped `1..4`, preserving Pass 2 `-n 0` serial wallclock pass), add XNU pre-flight check, and enforce `PGID` teardown |
| **Phase 2** | `lyrics-sync` | `scripts/run_web_unit_tests.py` | Edit | Replace raw `subprocess.run(..., timeout=...)` on `node --test` with shared `run_safe_node_test.py` / `PGID` sandbox |
| **Phase 2** | `lyrics-sync` | `.agents/quality/python-quality.json` | Edit | Lower `test` and `coverage` `--workers` from `"8"` to `"4"` *(load-bearing manifest; Phase 2 gated)* |
| **Phase 2** | `lyrics-sync` | `tests/unit/test_runner_pgid_and_memory_guards.py` | Create | Verify pre-flight Exit `75` / `BLOCKED` mapping, worker clamping, and zero-orphan `PGID` teardown |
| **Phase 2** | `nexus` | `scripts/run_flutter_tests.py` | Edit | Add XNU pre-flight check, clamp `_adaptive_concurrency()` to `<= 4` (`--concurrency=4`), lease shared `flock` slots (`DEFAULT_ISOLATE_BUDGET <= 8`), and enforce per-target wall timeout + `finally: os.killpg(pgid, SIGKILL)` *(zero edits to `pubspec.yaml`, `build.gradle*`, `Info.plist`, or `.agents/quality/**`)* |
| **Phase 3** | `android_digital_wallet` | `gradle.properties` | Edit | Enforce `-Xmx4g`, `org.gradle.workers.max=4`, `org.gradle.daemon.idletimeout=900000`, `kotlin.daemon.jvmargs=-Xmx2g`, and `kotlin.daemon.options=autoshutdownIdleSeconds=900` |
| **Phase 3** | `android_digital_wallet` | `scripts/quality_gate.sh`, `scripts/run_jacoco_coverage.sh`, `scripts/acceptance_check.sh` | Edit | Pass `--max-workers=4` to `./gradlew` and wrap execution in `PGID` teardown |
| **Phase 3** | `ios_digital_wallet` | `scripts/run_host_tests_cached.py` | Edit | Bound `ThreadPoolExecutor` (`max_workers=2`), add XNU pre-flight check, and wrap `swift test` in `start_new_session=True` + wall timeout + `finally: os.killpg(pgid, SIGKILL)` |
| **Phase 3** | `ios_digital_wallet` | `scripts/acceptance_check.sh` | Edit | Add `-parallel-testing-worker-count 2 -maximum-concurrent-test-simulator-destinations 2` and `PGID` teardown to `xcodebuild test` steps (`V4`, `V5`, `V6`) |

## Generic Safe Command Runner CLI Contract

File: `ai-agent-tools/scripts/safe_command_runner.py` (exposed via `d3nexus safe-run` and wrapped for Node via `skills/web-quality-check/resources/scripts/run_safe_node_test.py`).

### Command-Line Interface

```text
d3nexus safe-run \
  [--profile <raw|node|playwright|pytest|flutter|xcodebuild|gradle>] \
  [--raw-cmd] \
  [--cwd <dir>] \
  [--node-bin <node>] \
  [--no-strip-types] \
  [--max-concurrency <1..6>] \
  [--slots <1..6>] \
  [--test-timeout-ms <ms>] \
  [--wall-timeout-secs <secs>] \
  [--max-pgid-rss-mb <mb>] \
  -- <command_or_args...>
```

### Core Execution Mechanics

1. **Unified Host-Wide `fcntl.flock` Slot Pool (`TOTAL_GLOBAL_SLOTS = 8`)**:
   - Canonical lock directory: `/tmp/d3nexus-test-slots-<uid>/` (`mode 0o700`, `slot_0.lock` .. `slot_7.lock`), overridable via `D3N_TEST_SLOT_DIR`.
   - **Backward-Compatible Pool Unification with `D3Nexus`**: When `D3N_TEST_SLOT_DIR` is unset and `/tmp/d3nexus-node-test-slots-<uid>` does not yet exist, `safe_command_runner.py` creates a non-destructive symlink `/tmp/d3nexus-node-test-slots-<uid> -> /tmp/d3nexus-test-slots-<uid>` (never deleting an existing directory) and exports `D3N_TEST_SLOT_DIR=/tmp/d3nexus-test-slots-<uid>` to children. Consequently, `D3Nexus/scripts/quality/run_safe_node_test.py` and `d3nexus safe-run` across `lyrics-sync`, `nexus`, and mobile repos share one 8-slot workstation budget.
   - **Dynamic Memory-Pressure Slot Throttling**: Effective host memory headroom `min(memorystatus_level, reclaimable_ram_pct)` caps desired slots to `4` (`>= 25%`), `2` (`15..25%`), or `1` (`10..15%`). Single-file TDD runs and `--raw-cmd` default to `1` slot. If all 8 slots are occupied, the runner polls up to `D3N_SLOT_WAIT_TIMEOUT_SECS` (`60s` default) for `1` slot before exiting `75`.
   - **Re-Entrancy Guard**: Exports `D3N_SAFE_RUNNER_HELD_DIR=<resolved_slot_dir>` so a nested child invoking `safe-run` against the identical lock directory reuses `1` inherited slot instead of self-deadlocking, while hermetic unit tests supplying a fresh `D3N_TEST_SLOT_DIR` exercise full locking semantics.
2. **Pre-Flight XNU Memory and Low-Disk Gate (`Exit 75`)** (amended 2026-12-18):
   - Queries `sysctl -n kern.memorystatus_level` and `vm_stat` non-swap reclaimable RAM `(Pages free + Pages speculative + File-backed pages) * page_size / hw.memsize` (strictly excluding `Pages inactive`), `sysctl vm.swapusage` (`swap_used_gb`), and `os.statvfs('/System/Volumes/VM')` (`swap_free_gb`).
   - Exits `75` (`EX_TEMPFAIL`) before spawning any child when `memorystatus_level < 10` or `reclaimable_ram_pct < 10.0`, **or** when `swap_free_gb < 10.0` under memory pressure (`memorystatus_level <= 25` or `reclaimable_ram_pct < 15.0`, the Rule B test). Low disk space without memory pressure is never blocked, and `swap_used_gb` is reported but is never a condition.
3. **Stack Profile Normalization & Default Ceilings**:

| `--profile` | Child Command Normalization | Default `--max-concurrency` | Default `--wall-timeout-secs` | Default `--max-pgid-rss-mb` |
| --- | --- | --- | --- | --- |
| `raw` (`--raw-cmd`) | Executes `<command_or_args...>` verbatim (`1` slot default unless `--slots` specified) | `1` | `180s` | `2048 MB` |
| `node` | Prepends `<node_bin>`, auto-adds `--experimental-strip-types` unless `--no-strip-types` or all target files are `.js`/`.mjs`/`.cjs`, injects `--test-timeout=<20s\|60s cov>` and `--test-concurrency=<leased>`, preserves `--test-reporter-destination` pairs | `4` | `180s` (`360s` cov) | `2048 MB` (`<= 8` files), `4096 MB` (suite), `6144 MB` (cov) |
| `playwright` | Preserves `[npx --no-install]` prefix, injects or clamps `--workers=min(explicit_or_2, leased, 4)` | `2` | `300s` | `4096 MB` |
| `pytest` | Preserves `[nice ...] [uv run \| <venv>/bin/python -m] pytest` prefix; keeps `-n 0` serial untouched; clamps `-n auto` / `-n <N>` to `-n <leased>` (`<= 4`); does not auto-inject per-test `--timeout=60` | `4` (`1` when `-n` absent) | `300s` (`600s` `--cov`) | `3072 MB` (no `--cov`), `6144 MB` (`--cov` / ML) |
| `flutter` | Preserves `[fvm] flutter test` or `[fvm] dart test` prefix; injects or clamps `--concurrency=<leased>` (`<= 4`) | `4` | `300s` (`600s` `--coverage`) | `4096 MB` (`6144 MB` `--coverage`) |
| `xcodebuild` | Preserves `xcodebuild test ...`; injects or clamps `-parallel-testing-worker-count <min(2, leased)>` and `-maximum-concurrent-test-simulator-destinations 2` | `2` | `900s` | `8192 MB` |
| `gradle` | Preserves `./gradlew ...`; injects or clamps `--max-workers=<min(4, leased)>` (note: detached `GradleDaemon` runs outside the `./gradlew` client `PGID` and is bounded by `gradle.properties` + Layer 4 Tier 3b) | `4` | `600s` | `6144 MB` |

4. **Adaptive `PGID` Watchdog & Byte-Clean `stdout`**:
   - Spawns with `subprocess.Popen(..., start_new_session=True)` (`pgid = proc.pid`), inheriting `stdout`/`stderr` streams untouched and writing all `[safe_command_runner]` diagnostics strictly to `stderr`.
   - Polls `ps -axo pgid=,rss=` every `0.5s` (accelerating to `0.2s` when `pgid_rss_mb >= 0.5 * max_pgid_rss_mb` or `d(pgid_rss_mb)/dt >= 512 MB/s`). Breaching `max_pgid_rss_mb` or `wall_timeout_secs` triggers `os.killpg(pgid, signal.SIGKILL)` and exits `137` or `124`; `finally:` unconditionally sends `os.killpg(pgid, signal.SIGKILL)`.

## Global PreToolUse Command Guard Specification

Files:
- `ai-agent-tools/hooks/pre_tool_command_guard.py`
- `ai-agent-tools/hooks.json` (Antigravity plugin root, `"matcher": "run_command"`, `"command": "python3 hooks/pre_tool_command_guard.py"`, `"timeout": 5`)
- `ai-agent-tools/hooks/hooks.json` (Claude Code plugin manifest, `"matcher": "Bash"`, `"command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/pre_tool_command_guard.py\""`, `"timeout": 5`)

### Wire Protocol Compatibility

- **Antigravity (`"toolCall"` in stdin)**: Reads `toolCall.name == "run_command"` and `toolCall.args.CommandLine`; emits strict camelCase protojson containing **only** `decision`, optional `reason`, and optional `overwrite` (`{"CommandLine": "..."}`) — zero unrecognized keys.
- **Claude Code (`"tool_name"` in stdin)**: Reads `tool_name == "Bash"` and `tool_input.command`; emits `{}` on unchanged allow, `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": {**tool_input, "command": "..."}}}` on rewrite, or `"permissionDecision": "deny"` with `"permissionDecisionReason"` on hazards.
- **Fail-Open Guarantee**: Any unexpected internal parse or OS error logs to `stderr` and returns clean allow (`{"decision": "allow"}` or `{}`).

### Per-Stack Interception, Deny, and Idempotent Rewrite Rules

The guard splits compound commands across top-level `&&`, `||`, `;`, and newlines (tracking `cd <dir>` and `VAR=val`, ignoring backticks/`$(` inside single quotes `'...'`, and preserving unquoted shell globs):

| Stack / Command Pattern | Hard Deny Triggers (`decision: "deny"`) | Auto-Rewrite / Bounding Action (`overwrite.CommandLine`) | Idempotent Fast-Allow Condition |
| --- | --- | --- | --- |
| **Node (`node ... --test`, `npm test`)** | `--test-timeout=0`, `--test-concurrency=0`, `--test-concurrency > 6`, or raw `node --test` inside pipes `\|`, subshells `(...)`, `$(...)`, or heredocs `<<` | Rewrites raw `node ... --test` (and `package.json` `npm test` scripts still invoking raw `node --test`) to repo-local `scripts/quality/run_safe_node_test.py` if present, else `<KIT_ROOT>/skills/web-quality-check/resources/scripts/run_safe_node_test.py` | Already invokes `run_safe_node_test.py`, `safe_command_runner.py`, `d3nexus safe-run`, or `run_web_e2e.py`; non-test `node -e` / `astro` / `tsc` untouched |
| **Playwright (`[npx] playwright test`)** | `--timeout=0`, `--workers=0`, `--workers > 4`, `--workers=<pct>%` | Rewrites raw `[npx] playwright test` through `safe_command_runner.py --profile playwright -- ...` (injecting `--workers=2` when omitted) | Already wrapped by `safe_command_runner.py`, `run_web_e2e.py`, or `run_playwright_harness.py` |
| **Pytest (`[uv run \| python -m] pytest`)** | `-n auto`, `-n logical`, `-n <N>` / `--numprocesses=<N>` with `N > 4`, or `--timeout=0` *(note: `-n 0` serial mode is explicitly allowed)* | Rewrites all top-level unsupervised `pytest` invocations through `safe_command_runner.py --profile pytest -- ...` | Already wrapped by `safe_command_runner.py` or invoked via kit/repo supervised runners (`scripts/verify.sh`, `run_task_checks.py`, `run_python_tests.py`, `run_python_coverage.py`) |
| **Flutter / Dart (`[fvm] flutter test`, `dart test`)** | `--concurrency > 4` or `--timeout=none` / `--timeout 0` | Rewrites raw `[fvm] flutter test` / `dart test` clauses through `safe_command_runner.py --profile flutter -- ...` (clamping `--concurrency=4` + `PGID` teardown) | Already wrapped by `safe_command_runner.py` or `scripts/run_flutter_tests.py` |
| **iOS (`xcodebuild ... test`)** | `-parallel-testing-worker-count > 2` or `-maximum-concurrent-test-simulator-destinations > 2` | Rewrites raw `xcodebuild ... test` through `safe_command_runner.py --profile xcodebuild -- ...` (injecting `-parallel-testing-worker-count 2 -maximum-concurrent-test-simulator-destinations 2` + `PGID` teardown) | Already wrapped by `safe_command_runner.py` |
| **Android (`./gradlew ... test*` / `check` / `connected*Test`)** | `--max-workers > 4` | Rewrites raw `./gradlew` test/check clauses through `safe_command_runner.py --profile gradle -- ...` (injecting `--max-workers=4` + `PGID` teardown) | Already wrapped by `safe_command_runner.py`; non-test tasks (`spotlessCheck`, `--stop`, `help`) pass through if `--max-workers <= 4` |

## Centralized Layer 4 macOS OOM Guard Matrix

Files:
- `ai-agent-tools/scripts/_process_safety.py`
- `ai-agent-tools/scripts/macos_oom_guard.py` (`d3nexus oom-guard {check-once,daemon,install,uninstall,status}`)

### Preserved Production Invariants from `D3Nexus` (`b92ce1c6`)

1. **Wide Non-TTY Process Sampling**: Always invokes `ps -axww` and `ps -ww` so `LaunchAgent` non-TTY pipes never truncate arguments past column 132 behind long `/opt/homebrew/Cellar/python@.../Python.app/Contents/MacOS/Python` paths.
2. **Multi-Profile Real-Home Resolution**: `_default_home_dir()` resolves `pwd.getpwuid(os.getuid()).pw_dir` (never relying solely on `$HOME` inside `antigravity_homes/<profile>`) and stages both `macos_oom_guard.py` and `_process_safety.py` into `~/.local/share/d3nexus/` when `install` is explicitly run by the user (never auto-invoked by agents).
3. **Hypervisor vs OOM Protection Separation in `_process_safety.py`**: `is_protected_host_or_vm_process(cmd)` continues returning `True` strictly for hypervisors/Docker/OrbStack/Colima/Lima/QEMU VMs (and `False` for `agy --model ...` so agent dispatch watchdogs remain able to reap timed-out workers), while `macos_oom_guard.py` layers user-session Deny-Kill protection on top.
4. **XNU Memory Accounting & `44.0 GB` Non-Ephemeral Budget**: Preserves `kern.memorystatus_level` + non-swap reclaimable RAM (`Pages free + Pages speculative + File-backed pages`), low-disk immunity without current memory pressure (amended 2026-12-18; `swap_used_gb` is recorded but is never a kill condition, because macOS keeps swap allocated long after pressure ends), Birth-Baseline Velocity + `0.25s` micro-probe resample, `44.0 GB` `Protected + Tier 3` floor step-down (`3,072 MB -> 1,024 MB`), and `48.0 GB` `protected_footprint_pinch` warning. Rule B fires on these conditions:
   - Memory pressure: `memorystatus_level <= 25` or `reclaimable_ram_pct < 15.0`.
   - Critical (kills on the first tick): `memorystatus_level <= 6`, or `swap_free_gb < 5.0` under memory pressure.
   - Warning (kills on the second consecutive tick): `memorystatus_level <= 10`, or `reclaimable_ram_pct < 10.0`, or `swap_free_gb < 8.0` under memory pressure.
   - Otherwise `swap_free_gb < 15.0` only emits `low_disk_warning` (30-minute cooldown, no kill), whether or not swap is in use.

### Empirical Xcode Toolchain Carve-Out (`xcrun -f` Grounded)

On macOS Apple Silicon with Xcode installed, `xcrun -f swift-frontend` and `xcrun -f clang` resolve to:
- `/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/swift-frontend`
- `/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang`

A naive `comm.startswith("/Applications/") and ".app/" in comm` rule would misclassify runaway `swift-frontend` and `clang` compiler processes as Protected (`Never Kill`). Therefore, `_is_directly_protected` applies a narrow, exact carve-out:
- Paths under `/Applications/Xcode*.app/Contents/Developer/Toolchains/` or `/Applications/Xcode*.app/Contents/Developer/usr/bin/` whose executable basename is in `XCODE_CLI_WORKER_BINS` (`swift-frontend`, `swiftc`, `clang`, `clang++`, `xcodebuild`, `sourcekit-lsp`) are **not** marked Protected, allowing them to classify into Tier 2 (compilers/test runners) or Tier 3a (`sourcekit-lsp`).
- Everything else under `/Applications/*.app/` — including `Xcode.app/Contents/MacOS/Xcode`, `/Applications/Xcode*.app/Contents/Developer/Applications/Simulator.app/`, `Instruments.app`, `Android Studio.app`, `Antigravity IDE.app`, `Docker.app`, `OrbStack.app`, and all desktop browsers — remains **100% Protected (Never Kill)**.

### Extended 6-Stack Process Classification Matrix

| Category / Tier | Matching Rules (Same UID Only, `pid >= 100`) | Enforcement Policy |
| --- | --- | --- |
| **Protected (Never Kill — Evaluated First)** | `/System/*`; `/Applications/*.app/*` (except `XCODE_CLI_WORKER_BINS` under `Xcode*.app/Contents/Developer/{Toolchains,usr/bin}/`, keeping `Xcode.app` GUI, `Simulator.app`, and `Android Studio.app` Protected); `agy`, `*mcp*` (`run_mcp.py`), `pet server`, `openclaw-gateway`; `d3nexus` control-plane (`agy_quota.py`, `tasks_server.py`, `lifecycle_runner.py`, `bin/d3nexus`, `dev_config.py`, `resume_context.py`, `macos_oom_guard.py`, `safe_command_runner.py`); hypervisors/emulators/VMs (`com.apple.Virtualization*`, `com.docker.*`, `orbstack`, `colima`, `lima*`, `qemu-system*`, `emulator`, `containerd`, `vpnkit`); `postgres*`, `postmaster`, `redis-server`, `WindowServer`, `Terminal`, `iTerm2`, `tmux`, `zsh`, `bash`, `fish`, `ssh` | Unconditionally exempt under Rule A and Rule B |
| **Tier 1 — Orphaned Ephemeral Workers (Shed First)** | Any non-protected Tier 2 worker below whose `ppid == 1` (re-parented to `launchd`), excluding Tier 3a/3b processes | Rule A velocity/ceiling caps; Rule B first-choice victim (`RSS >= 512 MB`, descending RSS) |
| **Tier 2 — Active Ephemeral Test & Build Workers (Shed Second)** | **Web/JS**: `node`, `esbuild`, `workerd`, `bun`, `deno`, Playwright headless (`ms-playwright` / `--headless`); **Rust**: `rustc`, `cargo`, `cargo-nextest`, `clippy-driver`, `llvm-cov`, `cargo-llvm-cov`, `rustdoc`; **Python**: all non-protected `python*` / `Python` binaries, `ruff`, `mypy`, `pytest`, `uv` (excluding Tier 3b lineage); **Flutter/Dart**: `flutter_tester`, `dart`, `dartvm`, `dartaotruntime` (excluding Tier 3a Dart LSP / IDE daemons); **iOS/C++**: `swift-frontend`, `swiftc`, `clang`, `clang++`, `xcodebuild`; **Android/JVM ephemeral workers**: `java` whose `args` contain `org.gradle.process.internal.worker.GradleWorkerMain` | Rule A (`>= 8 GB` at `>= 1 GB/s`, `PGID >= 10 GB` at `>= 2 GB/s`, `> 12 GB` 2-tick, `>= 16 GB` 1-tick); Rule B second-choice victim (`RSS >= 1,536 MB`, descending RSS) |
| **Tier 3a — Respawnable IDE LSPs (Shed Before `3b`, Single-PID Only)** | `pyrefly`, `rust-analyzer`, `rust-analyzer-proc-macro-srv`, `sourcekit-lsp`, and `dart` / `dartvm` running `analysis_server.dart.snapshot`, `language-server`, `tooling-daemon`, `devtools --machine`, or `flutter_tools.snapshot daemon` *(never `os.killpg`, preventing collateral signal delivery to IDE Extension Host PGIDs)* | Rule A (`> 12 GB` 2-tick / `>= 16 GB` 1-tick); Rule B third-choice victim (`RSS >= 3,072 MB`, stepping down to `1,024 MB` when `Protected + Tier 3 > 44.0 GB` or `memorystatus_level <= 6`) |
| **Tier 3b — Standing Local Dev & Build Daemons (Shed Last, Single-PID Only)** | **Python/Web local servers**: `uvicorn`, `gunicorn`, `hypercorn`, `fastapi dev`, `celery`, `lyrics_sync.cli worker run`, `preview.mjs`, `astro dev` (+ `uv`/`multiprocessing` children); **Android/Kotlin build daemons**: `java` whose `args` explicitly contain `GradleDaemon` (`org.gradle.launcher.daemon.bootstrap.GradleDaemon`) or `KotlinCompileDaemon` (`org.jetbrains.kotlin.daemon.KotlinCompileDaemon`) | Rule A (`> 12 GB` 2-tick / `>= 16 GB` 1-tick); Rule B last-resort victim after Tier 1, Tier 2, and Tier 3a (`3,072 MB -> 1,024 MB` step-down floor) |
| **Unclassified Processes** | Any other user process (including non-Gradle/non-Kotlin `java` applications) | Never targeted by automated `SIGKILL` |

## Per-Repository Adaptation Plan

### 1. `lyrics-sync` (Python / ML / ETL & Vanilla JS Preview)

- **`scripts/run_python_tests.py` & `scripts/run_python_coverage.py`**:
  - Replace `--workers` default `"auto"` in `run_python_coverage.py` with `"4"` and clamp any requested `--workers` value (including `"8"` or `"auto"`) to `min(requested_or_4, leased_slots, 4)` while preserving Pass 2 `-n 0` serial execution for `wallclock`-marked tests.
  - Execute an XNU pre-flight memory and low-disk check before Pass 1 (mapping `Exit 75` to `EXIT_BLOCKED = 2` with an explicit diagnostic on `stderr` so `@quality_check` reports `BLOCKED` rather than triggering a Jetsam event).
  - Replace bare `subprocess.run(cmd, ...)` with a supervised `PGID` helper (`start_new_session=True`, per-pass wall-clock timeout `300s` / `600s` coverage, `SIGINT`/`SIGTERM` handler, and `finally: os.killpg(pgid, signal.SIGKILL)`).
- **`scripts/run_web_unit_tests.py`**:
  - Resolve `$D3NEXUS_KIT/skills/web-quality-check/resources/scripts/run_safe_node_test.py` (falling back to an internal `start_new_session=True` + `--test-concurrency=4` + `--test-timeout=20000` + `os.killpg` supervisor when `$D3NEXUS_KIT` is absent) so `.test.mjs` suites share the host 8-slot `flock` pool and never orphan Node coverage workers.
- **`.agents/quality/python-quality.json`** *(Phase 2, post-Gate-1)*:
  - Update `"--workers", "8"` to `"--workers", "4"` in both `"test"` and `"coverage"`.

### 2. `nexus` (Flutter / Dart Workspace)

- **Strict Boundary Preservation**: Do **not** modify `pubspec.yaml`, `android/app/build.gradle*`, `ios/Runner/Info.plist`, `packages/native_security/**`, or `.agents/quality/flutter-quality.json`.
- **`scripts/run_flutter_tests.py`**:
  - Run the XNU pre-flight RAM and low-disk check at startup (returning `EXIT_BLOCKED` before launching worker threads when host memory `< 10%`, or free disk `< 10 GB` under memory pressure).
  - Cap `_adaptive_concurrency()` at `4` (`4` for `>= 3` entrypoints, `2` for `< 3` entrypoints; never `8`) and lease target slots from `/tmp/d3nexus-test-slots-<uid>/` (`DEFAULT_ISOLATE_BUDGET` reduced from `12` to `8`, bounded by leased `flock` slots).
  - Harden `_ProcessSupervisor.spawn()` and unit execution with a mandatory per-target wall-clock timeout (`300s` default, configurable via `NEXUS_TARGET_TIMEOUT_SECS`) and unconditional `finally: os.killpg(pgid, signal.SIGKILL)` so timed-out or canceled `flutter_tester` and `dartvm` processes cannot leak to `PPID = 1`.

### 3. `android_digital_wallet` (Android Native Template)

- **`gradle.properties`**:
  - Pin bounded multi-worktree daemon heaps, worker counts, and 15-minute idle auto-shutdown:
    ```properties
    org.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g -XX:+UseParallelGC -Dfile.encoding=UTF-8
    org.gradle.workers.max=4
    org.gradle.daemon.idletimeout=900000
    kotlin.daemon.jvmargs=-Xmx2g -XX:MaxMetaspaceSize=512m
    kotlin.daemon.options=autoshutdownIdleSeconds=900
    ```
- **`scripts/quality_gate.sh`, `scripts/run_jacoco_coverage.sh`, `scripts/acceptance_check.sh`**:
  - Pass `--max-workers=4` on `./gradlew` invocations and run through `d3nexus safe-run --profile gradle` (with a POSIX `PGID` trap fallback when run standalone outside `d3nexus`).

### 4. `ios_digital_wallet` (iOS Native Template)

- **`scripts/run_host_tests_cached.py`**:
  - Cap `ThreadPoolExecutor` concurrency to `max_workers=2` (coordinated with `/tmp/d3nexus-test-slots-<uid>/`), add XNU pre-flight check, and execute `swift test --package-path <pkg> --enable-code-coverage` inside `start_new_session=True` with a `300s` per-package timeout and `finally: os.killpg(pgid, signal.SIGKILL)`.
- **`scripts/acceptance_check.sh`**:
  - Append `-parallel-testing-worker-count 2 -maximum-concurrent-test-simulator-destinations 2` to every `xcodebuild test` invocation (`V4`, `V5`, `V6`) and execute via `PGID`-isolated wrapper so simulator test runners terminate cleanly on abort.

## Phased Rollout and Verification Strategy

1. **Phase 1 — `ai-agent-tools` Hub & Centralized `macos_oom_guard.py` (Immediate After Gate 1 Approval)**:
   - Implement `scripts/safe_command_runner.py`, `skills/web-quality-check/resources/scripts/run_safe_node_test.py`, `skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py`, `hooks/pre_tool_command_guard.py` (`hooks.json` + `hooks/hooks.json`), `scripts/_process_safety.py` + `scripts/macos_oom_guard.py`, `bin/d3nexus` (`safe-run`, `oom-guard`), and skill/scaffolder documentation updates.
   - Verify via `tests/test_cross_repo_oom_guardrails.py` covering:
     - All 7 `safe_command_runner.py` profiles (`raw`, `node` TS + `.mjs` + `--test-reporter-destination` LCOV `stdout` purity, `playwright`, `pytest` `-n` clamping + `-n 0` preservation, `flutter`, `xcodebuild`, `gradle`), `/tmp/d3nexus-test-slots-<uid>` <-> `/tmp/d3nexus-node-test-slots-<uid>` lock unification, XNU pre-flight `Exit 75` vs static low-disk pass, `PGID` RSS ceiling `137`, and `SIGTERM` zero-orphan grandchild reaping.
     - `pre_tool_command_guard.py` across both Antigravity camelCase protojson and Claude Code `Bash` JSON schemas, single-quote `'...'` literal immunity, unquoted glob preservation, hazard denials across all 6 stacks, and bidirectional idempotency with `D3Nexus/.agents/hooks.json`.
     - `check_test_memory_hygiene.py` catching enumerable cyclic DOM mocks and ungrouped `subprocess.run(..., timeout=...)` multi-process test runners.
     - `macos_oom_guard.py` verifying `ps -axww` width, `pwd.getpwuid(os.getuid()).pw_dir` real-home resolution, `/Applications/Xcode.app/Contents/Developer/.../{swift-frontend,clang}` Tier 2 classification alongside `Xcode.app` / `Simulator.app` / `Android Studio.app` Protected immunity, `dart` & `flutter_tester` Tier 2 vs Dart LSP Tier 3a, `java` `GradleDaemon` / `KotlinCompileDaemon` Tier 3b vs arbitrary `java` unclassified immunity, `44.0 GB` budget step-down, and `--home-dir --skip-launchctl` staging without touching live `LaunchAgents`.
   - Run full `bash scripts/verify.sh --full` and `@quality_check` (`epic` profile) in `ai-agent-tools`, then close observation `id: 2436` via `d3nexus obs-close 2436`.
2. **Phase 2 — `lyrics-sync` & `nexus` Rollout**:
   - Apply surgical runner edits in `lyrics-sync` and `nexus`, run each repository's scoped unit/runner tests and `@quality_check` (`pr` profile), and verify zero `PPID = 1` survivors after simulated `SIGTERM` cancellation.
3. **Phase 3 — `android_digital_wallet` & `ios_digital_wallet` Template Rollout**:
   - Apply `gradle.properties` and runner script updates in both mobile template repositories, validate manifest contracts via `validate_android_quality.py` / `validate_ios_quality.py`, and run scoped runner verification.

## Dependencies and Risks

- **Idempotency with Existing `D3Nexus` Workspace Hook**: Antigravity merges plugin `hooks.json` and workspace `.agents/hooks.json` sequentially. Because both `hooks/pre_tool_command_guard.py` and `D3Nexus/scripts/hooks/pre_tool_node_test_guard.py` fast-allow any command whose executable is `python3` invoking `run_safe_node_test.py` or `safe_command_runner.py`, sequential execution in either order produces exactly one wrapper invocation.
- **Standalone Satellite Portability**: When `lyrics-sync`, `nexus`, `android_digital_wallet`, or `ios_digital_wallet` runs in CI or on a machine without `$D3NEXUS_KIT` installed, repo scripts fall back cleanly to an inline stdlib `start_new_session=True` + `os.killpg` helper so CI never breaks on missing plugin paths.
- **Skill Byte-Cap Enforcement**: `tests/test_lte_skill_mass.py` enforces `skills/subagent-driven-development/SKILL.md <= 20,480` bytes (currently `19,663` bytes). Detailed subagent test-concurrency instructions are placed in `skills/subagent-driven-development/implementer-prompt.md` with a concise `< 350`-byte reference in `SKILL.md`.
- **Live Host LaunchAgent Safety**: `gui/501/com.d3nexus.oom-guard` is currently running on this workstation. Automated tests exercise `install` / `uninstall` strictly with `--home-dir <tmp_dir> --skip-launchctl`, and agents never overwrite `~/Library/LaunchAgents/com.d3nexus.oom-guard.plist` without explicit human instruction.

## Shared Contract Warnings

`ai-agent-tools`, `android_digital_wallet`, and `ios_digital_wallet` have no `shared-contracts/` directory. Earlier read-only verification across `D3Nexus` (`lyrics-sync` `snapshot_id: sha256:6aff84e87f17d8f4022757ffb8f61262bccb86970ddc6640d3fff132ca09a385`; `nexus` `snapshot_id: sha256:f03ad5e201862f01ebfeaed06642466e63b4cc948ab691bd3e7b0e1aafd28872`) confirmed all shared contracts are `IN_SYNC` with zero warnings, and this design modifies zero wire contracts, HTTP routes, database schemas, or `shared-contracts/` files across any repository.

## Non-Goals

- Modifying production business logic, UI components, database migrations, or `shared-contracts/` files in any repository.
- Modifying `pubspec.yaml`, `android/app/build.gradle*`, `ios/Runner/Info.plist`, `packages/native_security/**`, or `.agents/quality/flutter-quality.json` in `nexus`.
- Creating per-repository OOM watchdog daemons outside `ai-agent-tools/scripts/macos_oom_guard.py`.
- Automatically executing `macos_oom_guard.py install` against the host `~/Library/LaunchAgents` directory without explicit developer confirmation.

## Shipped Announcement

Running parallel test suites and heavy compilers across Python, Web, Flutter, Android, and iOS worktrees no longer overwhelms workstation memory or leaves runaway background workers behind after a canceled run. Every test and build command launched by an agent now runs inside an isolated process group with bounded concurrency, pre-flight memory and swap checks, and instant cleanup on timeout or abort. A single shared memory circuit breaker also protects all six project stacks while keeping desktop applications, simulators, virtual machines, and databases completely untouched.

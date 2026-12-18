"""Unit and integration tests for Phase 1 cross-repo process isolation and macOS OOM guardrails.

Covers:
1. Generic Safe Command Runner (`scripts/safe_command_runner.py`, `run_safe_node_test.py`, `d3nexus safe-run`)
2. Global Multi-Stack `PreToolUse` Command Guard (`hooks/pre_tool_command_guard.py`, `hooks.json`, `hooks/hooks.json`)
3. Shift-Left Static Memory & Subprocess Hygiene (`check_test_memory_hygiene.py`)
4. Centralized Layer 4 `macos_oom_guard.py` & `_process_safety.py` (`d3nexus oom-guard`)
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import pwd
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
SAFE_RUNNER_PATH = REPO_ROOT / "scripts" / "safe_command_runner.py"
SAFE_NODE_RUNNER_PATH = (
    REPO_ROOT
    / "skills"
    / "web-quality-check"
    / "resources"
    / "scripts"
    / "run_safe_node_test.py"
)
HYGIENE_SCRIPT_PATH = (
    REPO_ROOT
    / "skills"
    / "web-quality-check"
    / "resources"
    / "scripts"
    / "check_test_memory_hygiene.py"
)
PRE_TOOL_GUARD_PATH = REPO_ROOT / "hooks" / "pre_tool_command_guard.py"
PROCESS_SAFETY_PATH = REPO_ROOT / "scripts" / "_process_safety.py"
OOM_GUARD_PATH = REPO_ROOT / "scripts" / "macos_oom_guard.py"


def _load_mod(name: str, path: Path) -> ModuleType:
    assert path.is_file(), f"Missing expected module file: {path}"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


# ==============================================================================
# 1. Generic Safe Command Runner & Shared Node Runner
# ==============================================================================


class TestSafeCommandRunner:
    @pytest.mark.parametrize(
        ("argv", "leased_slots", "expected_cmd"),
        [
            (
                ["--raw-cmd", "--", "echo", "hello"],
                1,
                ["echo", "hello"],
            ),
            (
                ["--profile", "node", "--", "tests/unit/a.test.ts"],
                3,
                [
                    "node",
                    "--experimental-strip-types",
                    "--test-timeout=20000",
                    "--test-concurrency=3",
                    "--test",
                    "tests/unit/a.test.ts",
                ],
            ),
            (
                [
                    "--profile",
                    "node",
                    "--",
                    "--experimental-test-coverage",
                    "--test-reporter=lcov",
                    "--test-reporter-destination=/tmp/raw.lcov",
                    "tests/js/a.test.mjs",
                ],
                2,
                [
                    "node",
                    "--test-timeout=60000",
                    "--test-concurrency=2",
                    "--test",
                    "--experimental-test-coverage",
                    "--test-reporter=lcov",
                    "--test-reporter-destination=/tmp/raw.lcov",
                    "tests/js/a.test.mjs",
                ],
            ),
            (
                [
                    "--profile",
                    "playwright",
                    "--",
                    "npx",
                    "--no-install",
                    "playwright",
                    "test",
                    "e2e/a.spec.ts",
                ],
                3,
                [
                    "npx",
                    "--no-install",
                    "playwright",
                    "test",
                    "e2e/a.spec.ts",
                    "--workers=2",
                ],
            ),
            (
                [
                    "--profile",
                    "pytest",
                    "--",
                    "uv",
                    "run",
                    "pytest",
                    "-n",
                    "auto",
                    "tests/",
                ],
                3,
                ["uv", "run", "pytest", "-n", "3", "tests/"],
            ),
            (
                [
                    "--profile",
                    "pytest",
                    "--",
                    "uv",
                    "run",
                    "pytest",
                    "-n",
                    "0",
                    "tests/test_wallclock.py",
                ],
                2,
                ["uv", "run", "pytest", "-n", "0", "tests/test_wallclock.py"],
            ),
            (
                [
                    "--profile",
                    "pytest",
                    "--",
                    "pytest",
                    "tests/test_single.py",
                    "-q",
                ],
                1,
                ["pytest", "tests/test_single.py", "-q"],
            ),
            (
                [
                    "--profile",
                    "flutter",
                    "--",
                    "fvm",
                    "flutter",
                    "test",
                    "--concurrency=8",
                    "test/a_test.dart",
                ],
                3,
                [
                    "fvm",
                    "flutter",
                    "test",
                    "--concurrency=3",
                    "test/a_test.dart",
                ],
            ),
            (
                [
                    "--profile",
                    "xcodebuild",
                    "--",
                    "xcodebuild",
                    "test",
                    "-scheme",
                    "Plugin",
                ],
                2,
                [
                    "xcodebuild",
                    "test",
                    "-scheme",
                    "Plugin",
                    "-parallel-testing-worker-count",
                    "2",
                    "-maximum-concurrent-test-simulator-destinations",
                    "2",
                ],
            ),
            (
                [
                    "--profile",
                    "gradle",
                    "--",
                    "./gradlew",
                    "testDebugUnitTest",
                    "--max-workers=8",
                ],
                3,
                ["./gradlew", "testDebugUnitTest", "--max-workers=3"],
            ),
        ],
    )
    def test_build_child_command_across_all_seven_profiles(
        self,
        tmp_path: Path,
        argv: list[str],
        leased_slots: int,
        expected_cmd: list[str],
    ) -> None:
        runner: Any = _load_mod("safe_command_runner", SAFE_RUNNER_PATH)
        cfg = runner.parse_runner_args(["--cwd", str(tmp_path), *argv])
        built = runner.build_child_command(cfg, leased_slots)
        assert built == expected_cmd
        # Refinement check: pytest profile never hard-injects --timeout=60
        if cfg.profile == "pytest":
            assert not any(tok.startswith("--timeout") for tok in built)
        if cfg.profile == "gradle":
            assert "GradleDaemon" in (runner.__doc__ or "")

    @pytest.mark.parametrize(
        ("metrics_dict", "expected_rc"),
        [
            (
                {
                    "memorystatus_level": 7,
                    "reclaimable_ram_pct": 8.5,
                    "swap_used_gb": 0.0,
                    "swap_free_gb": 30.0,
                },
                75,
            ),
            (
                {
                    "memorystatus_level": 25,
                    "reclaimable_ram_pct": 40.0,
                    "swap_used_gb": 0.0,
                    "swap_free_gb": 8.0,
                },
                75,
            ),
            (
                {
                    "memorystatus_level": 40,
                    "reclaimable_ram_pct": 14.9,
                    "swap_used_gb": 0.0,
                    "swap_free_gb": 8.0,
                },
                75,
            ),
            (
                {
                    "memorystatus_level": 40,
                    "reclaimable_ram_pct": 40.0,
                    "swap_used_gb": 2.5,
                    "swap_free_gb": 8.0,
                },
                0,
            ),
            (
                {
                    "memorystatus_level": 75,
                    "reclaimable_ram_pct": 60.0,
                    "swap_used_gb": 0.0,
                    "swap_free_gb": 8.0,
                },
                0,
            ),
        ],
    )
    def test_preflight_xnu_memory_and_active_swap_gate(
        self,
        tmp_path: Path,
        metrics_dict: dict[str, float | int],
        expected_rc: int,
    ) -> None:
        slot_dir = tmp_path / "slots"
        env = dict(os.environ)
        env["D3N_TEST_SLOT_DIR"] = str(slot_dir)
        env["D3N_SIMULATE_HOST_METRICS"] = json.dumps(metrics_dict)
        proc = subprocess.run(
            [
                sys.executable,
                str(SAFE_RUNNER_PATH),
                "--raw-cmd",
                "--",
                sys.executable,
                "-c",
                "raise SystemExit(0)",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == expected_rc, proc.stderr

    def test_low_disk_limits_match_the_guard(self) -> None:
        """The three scripts run standalone, so each keeps its own copy of these limits."""
        guard: Any = _load_mod("macos_oom_guard", OOM_GUARD_PATH)
        runner: Any = _load_mod("safe_command_runner", SAFE_RUNNER_PATH)
        sem: Any = _load_mod(
            "host_heavy_semaphore_limits",
            REPO_ROOT
            / "skills/quality_check/resources/scripts/_host_heavy_semaphore.py",
        )
        pressure = (
            guard.RULE_B_PRESSURE_MEM_LEVEL,
            guard.RULE_B_PRESSURE_RECLAIMABLE_PCT,
        )
        assert (runner.PRESSURE_MEM_LEVEL, runner.PRESSURE_RECLAIMABLE_PCT) == pressure
        assert (sem.PRESSURE_MEM_LEVEL, sem.PRESSURE_RECLAIMABLE_PCT) == pressure
        assert (
            sem.DEFAULT_LOW_SWAP_DISK_CRITICAL_GB,
            sem.DEFAULT_LOW_SWAP_DISK_GB,
        ) == (guard.RULE_B_CRIT_DISK_FREE_GB, guard.RULE_B_WARN_DISK_FREE_GB)

    def test_flock_slot_throttling_reentrancy_and_safe_legacy_symlink(
        self, tmp_path: Path
    ) -> None:
        runner: Any = _load_mod("safe_command_runner_slots", SAFE_RUNNER_PATH)

        # 1. Safe legacy symlink: creates symlink when legacy absent, NEVER deletes an existing dir
        canonical_dir = tmp_path / "canonical-slots"
        legacy_missing = tmp_path / "legacy-missing"
        runner.ensure_legacy_slot_symlink(canonical_dir, legacy_missing)
        assert legacy_missing.is_symlink()
        assert legacy_missing.resolve() == canonical_dir.resolve()

        legacy_real_dir = tmp_path / "legacy-existing-dir"
        legacy_real_dir.mkdir(parents=True)
        marker = legacy_real_dir / "slot_0.lock"
        marker.write_text("keep", encoding="utf-8")
        runner.ensure_legacy_slot_symlink(canonical_dir, legacy_real_dir)
        assert not legacy_real_dir.is_symlink()
        assert marker.read_text(encoding="utf-8") == "keep"

        # 2. Hold 6 of 8 slots -> multi-target run leases remaining 2 slots; nested re-entrant child never deadlocks when all 8 are held
        slot_dir = tmp_path / "pool8"
        slot_dir.mkdir(mode=0o700)
        held_fhs = []
        try:
            for idx in range(6):
                fh = (slot_dir / f"slot_{idx}.lock").open("a+", encoding="utf-8")
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                held_fhs.append(fh)

            env = dict(os.environ)
            env["D3N_TEST_SLOT_DIR"] = str(slot_dir)
            env["D3N_TRACE_SAFE_RUNNER"] = "1"
            env["D3N_SIMULATE_HOST_METRICS"] = json.dumps(
                {
                    "memorystatus_level": 80,
                    "reclaimable_ram_pct": 80.0,
                    "swap_used_gb": 0.0,
                    "swap_free_gb": 40.0,
                }
            )
            res = subprocess.run(
                [
                    sys.executable,
                    str(SAFE_RUNNER_PATH),
                    "--slots",
                    "4",
                    "--raw-cmd",
                    "--",
                    sys.executable,
                    "-c",
                    "print('CLEAN_STDOUT')",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert res.returncode == 0, res.stderr
            assert res.stdout == "CLEAN_STDOUT\n"
            assert "leased_slots=2" in res.stderr

            # Hold remaining 2 slots (all 8 locked) and verify D3N_SAFE_RUNNER_HELD_DIR re-entrancy succeeds immediately
            for idx in (6, 7):
                fh = (slot_dir / f"slot_{idx}.lock").open("a+", encoding="utf-8")
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                held_fhs.append(fh)

            env["D3N_SAFE_RUNNER_HELD_DIR"] = str(slot_dir.resolve())
            env["D3N_SLOT_WAIT_TIMEOUT_SECS"] = "0.3"
            nested = subprocess.run(
                [
                    sys.executable,
                    str(SAFE_RUNNER_PATH),
                    "--raw-cmd",
                    "--",
                    sys.executable,
                    "-c",
                    "print('REENTRANT_OK')",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert nested.returncode == 0, nested.stderr
            assert nested.stdout == "REENTRANT_OK\n"
        finally:
            for fh in held_fhs:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                fh.close()

    def test_pgid_sigterm_zero_orphan_teardown_and_rss_cap_kill(
        self, tmp_path: Path
    ) -> None:
        slot_dir = tmp_path / "pgid_slots"
        env = dict(os.environ)
        env["D3N_TEST_SLOT_DIR"] = str(slot_dir)

        spawner_py = (
            "import subprocess, sys, time\n"
            "gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "sys.stdout.write(f'GRANDCHILD_PID={gc.pid}\\n')\n"
            "sys.stdout.flush()\n"
            "time.sleep(60)\n"
        )
        wrapper = subprocess.Popen(
            [
                sys.executable,
                str(SAFE_RUNNER_PATH),
                "--raw-cmd",
                "--",
                sys.executable,
                "-c",
                spawner_py,
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert wrapper.stdout is not None
            line = wrapper.stdout.readline().strip()
            assert line.startswith("GRANDCHILD_PID="), line
            gc_pid = int(line.split("=", 1)[1])
            assert _pid_alive(gc_pid)
            wrapper.send_signal(signal.SIGTERM)
            wrapper.wait(timeout=5)
            time.sleep(0.1)
            assert not _pid_alive(gc_pid), "Grandchild must not survive SIGTERM"
        finally:
            if wrapper.poll() is None:
                wrapper.kill()
                wrapper.wait()

        # RSS cap breach -> exit 137
        rss_bomb_py = (
            "import time\n"
            "buf = bytearray(96 * 1024 * 1024)\n"
            "for i in range(0, len(buf), 4096):\n"
            "    buf[i] = 1\n"
            "time.sleep(10)\n"
        )
        rss_proc = subprocess.run(
            [
                sys.executable,
                str(SAFE_RUNNER_PATH),
                "--raw-cmd",
                "--max-pgid-rss-mb",
                "32",
                "--",
                sys.executable,
                "-c",
                rss_bomb_py,
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert rss_proc.returncode == 137, rss_proc.stderr
        assert "exceeded 32 MB RSS ceiling" in rss_proc.stderr

    def test_run_safe_node_test_vanilla_mjs_and_d3nexus_cli_wiring(
        self, tmp_path: Path
    ) -> None:
        help_res = subprocess.run(
            [sys.executable, str(D3NEXUS_BIN), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert help_res.returncode == 0
        assert "safe-run" in help_res.stdout
        assert "oom-guard" in help_res.stdout

        if shutil.which("node") is None:
            pytest.skip("node binary not installed")

        mjs_test = tmp_path / "vanilla.test.mjs"
        mjs_test.write_text(
            "import test from 'node:test';\n"
            "import assert from 'node:assert/strict';\n"
            "test('vanilla mjs works cleanly', () => { assert.equal(2 + 2, 4); });\n",
            encoding="utf-8",
        )
        dest_file = tmp_path / "report.tap"
        env = dict(os.environ)
        env["D3N_TEST_SLOT_DIR"] = str(tmp_path / "node_slots")
        env["D3N_TRACE_SAFE_RUNNER"] = "1"
        node_res = subprocess.run(
            [
                sys.executable,
                str(SAFE_NODE_RUNNER_PATH),
                "--cwd",
                str(tmp_path),
                "--",
                "--test-reporter=tap",
                f"--test-reporter-destination={dest_file}",
                "vanilla.test.mjs",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert node_res.returncode == 0, node_res.stderr
        assert node_res.stdout == ""
        assert dest_file.is_file() and "ok 1" in dest_file.read_text(encoding="utf-8")


# ==============================================================================
# 2. Global PreToolUse Guard & Shift-Left Static Memory Hygiene Linter
# ==============================================================================


class TestPreToolCommandGuard:
    def _invoke_agy(
        self, cmd_line: str, cwd: Path | None = None, tool_name: str = "run_command"
    ) -> dict[str, Any]:
        payload = {
            "conversationId": "conv-01",
            "hookEventName": "PreToolUse",
            "cwd": str(cwd or REPO_ROOT),
            "toolCall": {
                "id": "tc-1",
                "name": tool_name,
                "args": {"CommandLine": cmd_line},
            },
        }
        proc = subprocess.run(
            [sys.executable, str(PRE_TOOL_GUARD_PATH)],
            cwd=REPO_ROOT,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        parsed = json.loads(proc.stdout)
        assert set(parsed.keys()).issubset(
            {"decision", "reason", "overwrite", "permissionOverrides"}
        ), f"Foreign protojson keys emitted: {parsed}"
        return parsed

    def _invoke_claude(self, cmd_line: str, cwd: Path | None = None) -> dict[str, Any]:
        payload = {
            "session_id": "sess-01",
            "hook_event_name": "PreToolUse",
            "cwd": str(cwd or REPO_ROOT),
            "tool_name": "Bash",
            "tool_input": {"command": cmd_line, "timeout": 120000},
        }
        proc = subprocess.run(
            [sys.executable, str(PRE_TOOL_GUARD_PATH)],
            cwd=REPO_ROOT,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    def test_hook_manifests_and_fail_open_safety(self) -> None:
        agy_hooks = json.loads((REPO_ROOT / "hooks.json").read_text(encoding="utf-8"))
        assert "d3nexus-command-guard" in agy_hooks
        pre = agy_hooks["d3nexus-command-guard"]["PreToolUse"][0]
        assert pre["matcher"] == "run_command"
        assert "hooks/pre_tool_command_guard.py" in pre["hooks"][0]["command"]

        claude_hooks = json.loads(
            (REPO_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )
        claude_pre = claude_hooks["hooks"]["PreToolUse"][0]
        assert claude_pre["matcher"] == "Bash"
        assert "pre_tool_command_guard.py" in claude_pre["hooks"][0]["command"]

        # Malformed stdin fails open
        bad = subprocess.run(
            [sys.executable, str(PRE_TOOL_GUARD_PATH)],
            cwd=REPO_ROOT,
            input="{corrupt json",
            capture_output=True,
            text=True,
            check=False,
        )
        assert bad.returncode == 0
        assert json.loads(bad.stdout) == {"decision": "allow"}

    @pytest.mark.parametrize(
        "cmd",
        [
            "npx astro build",
            'node -e "console.log(1 + 1)"',
            "git commit -m 'avoid `node --test` and $(pytest) in raw scripts'",
            "xcodebuild -version",
            "xcodebuild build -scheme Plugin CODE_SIGNING_ALLOWED=NO",
            "./gradlew spotlessCheck",
            "bash scripts/verify.sh --static-only",
            f'python3 "{SAFE_NODE_RUNNER_PATH}" -- tests/a.test.ts',
            f'python3 "{SAFE_RUNNER_PATH}" --profile pytest -- pytest tests/a.py',
        ],
    )
    def test_fast_allows_non_test_and_already_supervised_commands(
        self, cmd: str
    ) -> None:
        assert self._invoke_agy(cmd) == {"decision": "allow"}
        assert self._invoke_claude(cmd) == {}

    @pytest.mark.parametrize(
        ("raw_cmd", "expected_marker"),
        [
            (
                "cd apps/web && FOO=1 node --experimental-strip-types --test tests/unit/*dom*.test.ts",
                "run_safe_node_test.py",
            ),
            (
                "npx playwright test tests/e2e/smoke.spec.ts",
                "--profile playwright",
            ),
            (
                "pytest tests/unit/test_plain.py -q",
                "--profile pytest",
            ),
            (
                "uv run pytest -n 4 tests/",
                "--profile pytest",
            ),
            (
                "uv run pytest -n 0 tests/test_wallclock.py",
                "--profile pytest",
            ),
            (
                "fvm flutter test test/widget_test.dart",
                "--profile flutter",
            ),
            (
                "xcodebuild test -scheme App -destination 'platform=iOS Simulator,name=iPhone 17 Pro'",
                "--profile xcodebuild",
            ),
            (
                "./gradlew testDebugUnitTest",
                "--profile gradle",
            ),
        ],
    )
    def test_auto_rewrites_all_six_stacks_and_remains_idempotent(
        self, raw_cmd: str, expected_marker: str
    ) -> None:
        out = self._invoke_agy(raw_cmd)
        assert out["decision"] == "allow"
        rewritten = out.get("overwrite", {}).get("CommandLine", "")
        assert expected_marker in rewritten, rewritten
        if "*dom*.test.ts" in raw_cmd:
            assert "tests/unit/*dom*.test.ts" in rewritten
            assert "'tests/unit/*dom*.test.ts'" not in rewritten

        # Second pass is strictly idempotent (zero double-wrap)
        assert self._invoke_agy(rewritten) == {"decision": "allow"}

        # Claude Code wire format parity
        c_out = self._invoke_claude(raw_cmd)
        c_hook = c_out["hookSpecificOutput"]
        assert c_hook["permissionDecision"] == "allow"
        assert c_hook["updatedInput"]["timeout"] == 120000
        assert expected_marker in c_hook["updatedInput"]["command"]
        assert self._invoke_claude(c_hook["updatedInput"]["command"]) == {}

    @pytest.mark.parametrize(
        "hazardous_cmd",
        [
            "node --experimental-strip-types --test --test-concurrency=0 tests/a.test.ts",
            "node --experimental-strip-types --test --test-concurrency=8 tests/a.test.ts",
            "node --experimental-strip-types --test --test-timeout=0 tests/a.test.ts",
            "node --experimental-strip-types --test tests/a.test.ts | tee /tmp/out.log",
            "OUT=$(node --experimental-strip-types --test tests/a.test.ts)",
            "bash <<'EOF'\nnode --experimental-strip-types --test tests/a.test.ts\nEOF",
            "npx playwright test --workers=6 tests/e2e/a.spec.ts",
            "npx playwright test --timeout=0 tests/e2e/a.spec.ts",
            "uv run pytest -n auto tests/",
            "pytest -n logical tests/",
            "pytest -n 8 tests/",
            "pytest --timeout=0 tests/",
            "fvm flutter test --concurrency=8 test/a_test.dart",
            "flutter test --timeout=none test/a_test.dart",
            "xcodebuild test -scheme App -parallel-testing-worker-count 4",
            "xcodebuild test -scheme App -maximum-concurrent-test-simulator-destinations 4",
            "./gradlew testDebugUnitTest --max-workers=8",
        ],
    )
    def test_hard_denies_unbounded_flags_and_unsafe_node_embeds(
        self, hazardous_cmd: str
    ) -> None:
        agy_out = self._invoke_agy(hazardous_cmd)
        assert agy_out["decision"] == "deny", hazardous_cmd
        assert agy_out.get("reason")

        claude_out = self._invoke_claude(hazardous_cmd)
        assert claude_out["hookSpecificOutput"]["permissionDecision"] == "deny"


class TestMemoryHygieneStaticCheck:
    def test_detects_enumerable_dom_mock_cycles_and_runner_subprocess_leaks(
        self, tmp_path: Path
    ) -> None:
        bad_mock = tmp_path / "tests" / "helpers" / "dom-mock.ts"
        bad_mock.parent.mkdir(parents=True)
        bad_mock.write_text(
            "export class MockNode {\n"
            "  parentNode: MockNode | null = null;\n"
            "  childNodes: MockNode[] = [];\n"
            "  children: MockNode[] = [];\n"
            "}\n"
            "globalThis.window = globalThis;\n",
            encoding="utf-8",
        )
        bad_runner = tmp_path / "scripts" / "run_web_unit_tests.py"
        bad_runner.parent.mkdir(parents=True)
        bad_runner.write_text(
            "import subprocess\n"
            "def main():\n"
            "    subprocess.run(['node', '--test', 'tests/a.mjs'], timeout=60)\n",
            encoding="utf-8",
        )
        # Non-runner utility script running git with timeout must NOT be false-flagged
        benign_util = tmp_path / "scripts" / "doctor_helper.py"
        benign_util.write_text(
            "import subprocess\n"
            "def git_head():\n"
            "    subprocess.run(['git', 'status'], timeout=2)\n",
            encoding="utf-8",
        )

        fail_res = subprocess.run(
            [
                sys.executable,
                str(HYGIENE_SCRIPT_PATH),
                "--root",
                str(tmp_path),
                "--all-files",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert fail_res.returncode == 1, fail_res.stdout
        report = json.loads(fail_res.stdout)
        rules = {f["rule"] for f in report["findings"]}
        files = {f["file"] for f in report["findings"]}
        assert "HLT-DOM-MOCK-ENUM" in rules
        assert "HLT-SUBPROC-PGID" in rules
        assert "scripts/doctor_helper.py" not in files

        # Fix both files -> exits 0
        bad_mock.write_text(
            "function hide(t: object, keys: string[]) {\n"
            "  for (const k of keys) Object.defineProperty(t, k, { enumerable: false, writable: true, configurable: true });\n"
            "}\n"
            "export class MockNode {\n"
            "  parentNode: MockNode | null = null;\n"
            "  childNodes: MockNode[] = [];\n"
            "  children: MockNode[] = [];\n"
            "  constructor() { hide(this, ['parentNode', 'childNodes', 'children']); }\n"
            "}\n"
            "Object.defineProperty(globalThis, 'window', { value: globalThis, enumerable: false, configurable: true });\n",
            encoding="utf-8",
        )
        bad_runner.write_text(
            "import os, signal, subprocess\n"
            "def main():\n"
            "    p = subprocess.Popen(['node', '--test', 'tests/a.mjs'], start_new_session=True)\n"
            "    try:\n"
            "        p.wait(timeout=60)\n"
            "    finally:\n"
            "        os.killpg(p.pid, signal.SIGKILL)\n",
            encoding="utf-8",
        )
        ok_res = subprocess.run(
            [
                sys.executable,
                str(HYGIENE_SCRIPT_PATH),
                "--root",
                str(tmp_path),
                "--all-files",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ok_res.returncode == 0, ok_res.stdout


# ==============================================================================
# 3. Centralized Layer 4 macos_oom_guard.py & _process_safety.py
# ==============================================================================


class TestCentralizedMacosOomGuard:
    def test_six_stack_classification_xcode_carveout_and_protected_precedence(
        self,
    ) -> None:
        ps_mod: Any = _load_mod("_process_safety_p1", PROCESS_SAFETY_PATH)
        guard: Any = _load_mod("macos_oom_guard_p1", OOM_GUARD_PATH)

        assert (
            ps_mod.is_protected_host_or_vm_process(
                "/Applications/OrbStack.app/Contents/MacOS/orbstack"
            )
            is True
        )
        assert (
            ps_mod.is_protected_host_or_vm_process("agy --model gemini-4-carbon-high")
            is False
        )

        uid = os.getuid()
        PS = guard.ProcSample
        samples = [
            # Protected apps, IDEs, Simulators, VMs, agents, DBs
            PS(
                201,
                1,
                201,
                uid,
                4200.0,
                3600.0,
                "/Applications/Antigravity IDE.app/Contents/MacOS/Antigravity",
                "/Applications/Antigravity IDE.app/Contents/MacOS/Antigravity",
            ),
            PS(
                202,
                1,
                202,
                uid,
                3100.0,
                3600.0,
                "/Applications/Xcode.app/Contents/MacOS/Xcode",
                "/Applications/Xcode.app/Contents/MacOS/Xcode",
            ),
            PS(
                203,
                1,
                203,
                uid,
                2200.0,
                3600.0,
                "/Applications/Xcode.app/Contents/Developer/Applications/Simulator.app/Contents/MacOS/Simulator",
                "/Applications/Xcode.app/Contents/Developer/Applications/Simulator.app/Contents/MacOS/Simulator",
            ),
            PS(
                204,
                1,
                204,
                uid,
                3500.0,
                3600.0,
                "/Applications/Android Studio.app/Contents/MacOS/studio",
                "/Applications/Android Studio.app/Contents/MacOS/studio",
            ),
            PS(
                205,
                1,
                205,
                uid,
                1800.0,
                3600.0,
                "/Users/dev/.gemini/bin/agy",
                "/Users/dev/.gemini/bin/agy --hub",
            ),
            PS(
                206,
                205,
                206,
                uid,
                400.0,
                3600.0,
                "/Users/dev/mcp/.venv/bin/python",
                "/Users/dev/mcp/.venv/bin/python /Users/dev/mcp/run_mcp.py",
            ),
            PS(
                207,
                1,
                207,
                uid,
                5000.0,
                3600.0,
                "/opt/homebrew/bin/qemu-system-aarch64",
                "/opt/homebrew/bin/qemu-system-aarch64 -avd Pixel_8",
            ),
            PS(
                208,
                1,
                208,
                uid,
                1100.0,
                3600.0,
                "postgres",
                "postgres -D /opt/homebrew/var/postgresql@16",
            ),
            # Tier 1 orphaned worker (ppid == 1)
            PS(
                301,
                1,
                301,
                uid,
                1900.0,
                40.0,
                "/Users/dev/fvm/versions/3.47.0/bin/cache/artifacts/engine/darwin-x64/flutter_tester",
                "flutter_tester --non-interactive test/a_test.dart",
            ),
            # Tier 2 ephemeral workers across JS, Rust, Python, Dart/Flutter, Xcode Swift/Clang, GradleWorkerMain
            PS(
                401,
                900,
                401,
                uid,
                1500.0,
                15.0,
                "/opt/homebrew/bin/node",
                "node --test a.test.ts",
            ),
            PS(402, 900, 402, uid, 2400.0, 30.0, "rustc", "rustc src/lib.rs"),
            PS(
                403,
                900,
                403,
                uid,
                1700.0,
                12.0,
                "/opt/homebrew/Cellar/python@3.15/Frameworks/Python.framework/Resources/Python.app/Contents/MacOS/Python",
                "Python -",
            ),
            PS(
                404,
                900,
                404,
                uid,
                1600.0,
                20.0,
                "/Users/dev/fvm/versions/3.47.0/bin/cache/dart-sdk/bin/dart",
                "dart run build_runner build",
            ),
            PS(
                405,
                900,
                405,
                uid,
                2800.0,
                25.0,
                "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/swift-frontend",
                "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/swift-frontend -c App.swift",
            ),
            PS(
                406,
                900,
                406,
                uid,
                1900.0,
                18.0,
                "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang",
                "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang -cc1 bridge.c",
            ),
            PS(
                407,
                900,
                407,
                uid,
                1800.0,
                22.0,
                "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java",
                "java worker.org.gradle.process.internal.worker.GradleWorkerMain",
            ),
            # Tier 3a respawnable LSPs (Pyrefly, Rust-Analyzer, Dart LSP, SourceKit-LSP)
            PS(
                501,
                201,
                201,
                uid,
                2700.0,
                1200.0,
                "/repo/.venv/bin/pyrefly",
                "/repo/.venv/bin/pyrefly lsp",
            ),
            PS(
                502,
                201,
                201,
                uid,
                2200.0,
                1200.0,
                "/Users/dev/fvm/versions/3.47.0/bin/cache/dart-sdk/bin/dart",
                "dart language-server --protocol=lsp",
            ),
            PS(
                503,
                202,
                202,
                uid,
                2100.0,
                1200.0,
                "/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin/sourcekit-lsp",
                "sourcekit-lsp",
            ),
            # Tier 3b standing local servers + GradleDaemon & KotlinCompileDaemon
            PS(
                601,
                1,
                601,
                uid,
                1600.0,
                1800.0,
                "/repo/.venv/bin/python3",
                "/repo/.venv/bin/python3 -m uvicorn app.main:app",
            ),
            PS(
                602,
                1,
                602,
                uid,
                3800.0,
                1800.0,
                "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java",
                "java -Xmx4g org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.12",
            ),
            PS(
                603,
                1,
                603,
                uid,
                2100.0,
                1800.0,
                "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java",
                "java -Xmx2g org.jetbrains.kotlin.daemon.KotlinCompileDaemon",
            ),
            # Unrelated Java desktop/CLI process -> must remain unclassified (never killed)
            PS(
                701,
                900,
                701,
                uid,
                2500.0,
                600.0,
                "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java",
                "java -jar plantuml.jar",
            ),
        ]

        by_pid = {
            cp.pid: cp.tier
            for cp in guard.classify_processes(samples, current_uid=uid, self_pid=99999)
        }
        for prot_pid in (201, 202, 203, 204, 205, 206, 207, 208):
            assert by_pid[prot_pid] == "protected", (
                f"PID {prot_pid} got {by_pid[prot_pid]}"
            )
        assert by_pid[301] == "1"
        for t2_pid in (401, 402, 403, 404, 405, 406, 407):
            assert by_pid[t2_pid] == "2", f"PID {t2_pid} got {by_pid[t2_pid]}"
        for t3a_pid in (501, 502, 503):
            assert by_pid[t3a_pid] == "3a", f"PID {t3a_pid} got {by_pid[t3a_pid]}"
        for t3b_pid in (601, 602, 603):
            assert by_pid[t3b_pid] == "3b", f"PID {t3b_pid} got {by_pid[t3b_pid]}"
        assert by_pid[701] == "unclassified"

    @pytest.mark.parametrize(
        ("level", "reclaimable_pct", "swap_used_gb", "disk_free_gb", "tick_events"),
        [
            pytest.param(
                85, 34.12, 4.03, 14.21, ("low_disk_warning", None), id="stale-swap"
            ),
            pytest.param(
                75, 30.0, 4.0, 7.0, ("low_disk_warning", None), id="disk-below-8gb"
            ),
            pytest.param(
                20, 12.0, 6.0, 7.0, (None, "kill_rule_b"), id="pressure-disk-warn"
            ),
            pytest.param(
                20,
                12.0,
                6.0,
                4.5,
                ("kill_rule_b", "kill_rule_b"),
                id="pressure-disk-critical",
            ),
            pytest.param(
                60, 9.0, 0.0, 40.0, (None, "kill_rule_b"), id="low-reclaimable-ram"
            ),
        ],
    )
    def test_rule_b_low_disk_kills_only_under_current_memory_pressure(
        self,
        tmp_path: Path,
        level: int,
        reclaimable_pct: float,
        swap_used_gb: float,
        disk_free_gb: float,
        tick_events: tuple[str | None, str | None],
    ) -> None:
        guard: Any = _load_mod("macos_oom_guard_rule_b", OOM_GUARD_PATH)
        uid = os.getuid()
        killed: list[int] = []

        def fake_kill(pid: int, _pgid: int, _kill_pgid: bool) -> list[int]:
            killed.append(pid)
            return [pid]

        audit_log = tmp_path / "oom_audit.jsonl"
        state = guard.GuardState(audit_log_path=audit_log, enable_notifications=False)
        host = guard.HostTelemetry(
            level, reclaimable_pct, 20.0, 5.0, swap_used_gb, disk_free_gb
        )
        worker = guard.ProcSample(
            801, 800, 801, uid, 1638.4, 20.0, "rustc", "rustc --crate-name demo"
        )
        results = [
            guard.evaluate_tick(
                state=state,
                now_ts=now_ts,
                host=host,
                raw_procs=[worker],
                current_uid=uid,
                kill_fn=fake_kill,
            )
            for now_ts in (2000.0, 2000.5)
        ]

        assert tuple(r.event_kind for r in results) == tick_events
        assert killed == [801] * tick_events.count("kill_rule_b")
        records = [json.loads(ln) for ln in audit_log.read_text().splitlines()]
        assert [r["event_kind"] for r in records] == [e for e in tick_events if e]
        for rec in records:
            assert rec["host_snapshot"]["swap_used_gb"] == swap_used_gb
            if rec["event_kind"] == "low_disk_warning":
                assert f"{swap_used_gb:.1f} GB swap in use" in rec["command"]

    def test_tick_engine_budget_stepdown_single_pid_tier3_kill_and_hermetic_install(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        guard: Any = _load_mod("macos_oom_guard_ticks", OOM_GUARD_PATH)
        uid = os.getuid()
        PS = guard.ProcSample

        # Verify _default_home_dir resolves pw_dir even when HOME is inside antigravity_homes/<profile>
        expected_pw_home = Path(pwd.getpwuid(uid).pw_dir).resolve()
        monkeypatch.setenv("HOME", str(tmp_path / "antigravity_homes" / "fake_profile"))
        assert guard._default_home_dir() == expected_pw_home

        killed_calls: list[tuple[int, int, bool]] = []

        def fake_kill(pid: int, pgid: int, kill_pgid: bool) -> list[int]:
            killed_calls.append((pid, pgid, kill_pgid))
            return [pid]

        audit_log = tmp_path / "oom_audit.jsonl"

        # 1. Static low disk (<15 GB) with 0 swap -> low_disk_warning, 0 kills
        s_disk = guard.GuardState(audit_log_path=audit_log, enable_notifications=False)
        r_disk = guard.evaluate_tick(
            state=s_disk,
            now_ts=10.0,
            host=guard.HostTelemetry(75, 60.0, 38.4, 0.5, 0.0, 11.0),
            raw_procs=[
                PS(301, 1, 301, uid, 2200.0, 20.0, "flutter_tester", "flutter_tester")
            ],
            current_uid=uid,
            kill_fn=fake_kill,
        )
        assert r_disk.event_kind == "low_disk_warning"
        assert killed_calls == []

        # 2. Protected (36 GB) + Tier 3a Dart LSP (2.4 GB, sharing IDE PGID 201!) + Tier 3b GradleDaemon (2.9 GB) = 41.3 GB,
        #    critical emergency memorystatus_level=5 -> steps Tier 3 floor to 1024 MB, kills Tier 3a Dart LSP (502) BEFORE
        #    Tier 3b GradleDaemon (602), AND passes kill_pgid=False so IDE PGID 201 is NEVER signaled!
        s_emerg = guard.GuardState(audit_log_path=audit_log, enable_notifications=False)
        r_emerg = guard.evaluate_tick(
            state=s_emerg,
            now_ts=20.0,
            host=guard.HostTelemetry(5, 4.5, 2.9, 18.0, 6.0, 11.0),
            raw_procs=[
                PS(
                    201,
                    1,
                    201,
                    uid,
                    36864.0,
                    7200.0,
                    "/Applications/Antigravity IDE.app/Contents/MacOS/Antigravity",
                    "/Applications/Antigravity IDE.app/Contents/MacOS/Antigravity",
                ),
                PS(
                    502,
                    201,
                    201,
                    uid,
                    2400.0,
                    1200.0,
                    "/Users/dev/fvm/versions/3.47.0/bin/cache/dart-sdk/bin/dart",
                    "dart language-server --protocol=lsp",
                ),
                PS(
                    602,
                    1,
                    602,
                    uid,
                    2900.0,
                    1800.0,
                    "/Library/Java/JavaVirtualMachines/temurin-21.jdk/Contents/Home/bin/java",
                    "java -Xmx4g org.gradle.launcher.daemon.bootstrap.GradleDaemon 8.12",
                ),
            ],
            current_uid=uid,
            kill_fn=fake_kill,
        )
        assert r_emerg.event_kind == "kill_rule_b"
        assert r_emerg.victim_tier == "3a"
        assert killed_calls == [(502, 201, False)]

        # 3. Hermetic install / status / uninstall strictly inside --home-dir tmp_path with --skip-launchctl
        isolated_home = tmp_path / "isolated_home"
        ins = subprocess.run(
            [
                sys.executable,
                str(OOM_GUARD_PATH),
                "install",
                "--home-dir",
                str(isolated_home),
                "--skip-launchctl",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ins.returncode == 0, ins.stderr
        assert (isolated_home / ".local/share/d3nexus/macos_oom_guard.py").is_file()
        assert (isolated_home / ".local/share/d3nexus/_process_safety.py").is_file()
        plist_file = isolated_home / "Library/LaunchAgents/com.d3nexus.oom-guard.plist"
        assert plist_file.is_file()

        sts = subprocess.run(
            [
                sys.executable,
                str(OOM_GUARD_PATH),
                "status",
                "--home-dir",
                str(isolated_home),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert sts.returncode == 0
        assert json.loads(sts.stdout)["plist_installed"] is True

        uni = subprocess.run(
            [
                sys.executable,
                str(OOM_GUARD_PATH),
                "uninstall",
                "--home-dir",
                str(isolated_home),
                "--skip-launchctl",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert uni.returncode == 0
        assert not plist_file.exists()

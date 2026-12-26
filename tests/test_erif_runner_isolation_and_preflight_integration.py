"""Integration tests for detached review worktree isolation, signals, startup timeout, and fast preflight.

Covers BDD scenarios:
- ERIF-HP-04: Pinned review_worktree isolates prechecks and execution from concurrent source commits,
  serializes same-target review and record-decision writers, and streams live_log_path.
- ERIF-EC-03: Invocation-attributed startup_idle_timeout kills silent streaming CLIs and frozen
  buffered claude/agy CLIs despite concurrent same-profile session activity while keeping active
  buffered CLIs alive.
- ERIF-ST-01: Rogue tree_modified candidate (including staged edits and commits) rotates cleanly
  under --auto-quota and fails closed exit 2 in single-CLI mode while keeping source_wt clean.
- ERIF-ST-02: Runtime OAuth refresh failure and structured AGY_ERROR banners rotate under
  --auto-quota while 12-line 429 prose essay stays bad_review exit 2.
- ERIF-AR-02: SIGTERM/SIGHUP signal guard, pre-allocated owner_id lease try/finally, and
  _terminate_process_group reap SIG_IGN grandchildren, release agy pool leases across mid-acquire,
  pre-spawn, and spawn windows, and delete review_worktree.
- ERIF-FR-03: Dirty tree lists every blocking file on exit 2 and zero-candidate preflight exits 3
  with quota reset times without mutating leases or running prechecks.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping
import concurrent.futures
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
EXT_REVIEW_SCRIPT = REVIEW_SCRIPTS_DIR / "run_external_review.py"

for _p in (SCRIPTS_DIR, REVIEW_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_module("run_external_review", EXT_REVIEW_SCRIPT)
pool: Any = _load_module("agy_profile_pool", SCRIPTS_DIR / "agy_profile_pool.py")


@pytest.fixture(autouse=True)
def _reset_rer_overrides() -> Any:
    yield
    for attr in (
        "_pool_override",
        "_quota_fetcher_override",
        "_launcher_override",
        "_preflight_override",
        "_binary_resolver_override",
        "_resident_probe_override",
    ):
        if hasattr(rer, attr):
            setattr(rer, attr, None)


def _hermetic_env(
    home_dir: Path,
    bin_dir: Path | None = None,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    path_val = (
        f"{bin_dir}{os.pathsep}{base.get('PATH', '')}"
        if bin_dir is not None
        else base.get("PATH", "")
    )
    env = {
        **base,
        "PATH": path_val,
        "HOME": str(home_dir),
        "REAL_HOME": str(home_dir),
        "AGY_PROFILE": "",
        "ANTIGRAVITY_PROFILE": "",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "ERIF Test",
        "GIT_AUTHOR_EMAIL": "erif@example.com",
        "GIT_COMMITTER_NAME": "ERIF Test",
        "GIT_COMMITTER_EMAIL": "erif@example.com",
    }
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _seed_pool(
    real_home: Path,
    profiles: list[tuple[str, int]],
    *,
    extra_args: list[str] | None = None,
) -> None:
    d3_dir = real_home / ".d3nexus"
    d3_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    for name, prio in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
        entries.append({"profile": name, "priority": prio, "max_concurrent": 2})
    (d3_dir / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": entries,
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": extra_args or [],
            }
        ),
        encoding="utf-8",
    )


def _install_bin(bin_dir: Path, name: str, script: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / name
    target.write_text(script, encoding="utf-8")
    target.chmod(0o755)
    return target


def _init_ready_epic_repo(
    tmp_path: Path,
    *,
    repo_name: str = "repo",
    epic_slug: str = "demo_epic",
    design_model: str = "qwen2.5-coder:32b",
    integration_cmd: str = "true",
) -> tuple[Path, Path, str, str, dict[str, str]]:
    """Create a hermetic git repo with a check_epic_readiness-passing epic strictly in tmp_path."""
    home_dir = tmp_path / f"home_{repo_name}"
    home_dir.mkdir(parents=True, exist_ok=True)
    env = _hermetic_env(home_dir)

    repo = tmp_path / repo_name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(
        "build/\n.devtool/state/\n.devtool/logs/\n.worktrees/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(retries: int = 1) -> bool:\n    return retries > 0\n",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_demo_integration.py").write_text(
        "def test_demo_hp_01() -> None:\n"
        '    """[DEMO-HP-01] Acquire lock returns True."""\n'
        "    assert True\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Base commit")
    base_sha = _git(repo, env, "rev-parse", "HEAD")

    epic_dir = repo / ".devtool" / "epic" / epic_slug
    features_dir = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    (epic_dir / f"2026-12-17-{epic_slug}-design.md").write_text(
        "# Demo Design Spec\n\n"
        "## Table of Contents\n\n"
        "- [Goal](#goal)\n"
        "- [Acceptance](#acceptance)\n\n"
        "## Goal\n\n"
        "Keep lock acquisition deterministic.\n\n"
        "## Acceptance\n\n"
        "Lock acquisition returns True.\n",
        encoding="utf-8",
    )
    (epic_dir / f"{epic_slug}.md").write_text(
        "# Demo High-Level Design\n\n"
        "## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Impact Analysis](#impact-analysis)\n"
        "- [Shared Contract Impact](#shared-contract-impact)\n"
        "- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        f"- **Design model**: `{design_model}`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Bounded lock backoff default\n\n"
        "- **Assumption**: `acquire_lock` returns without sleeping.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "### LCD-2: Positive retry threshold\n\n"
        "- **Assumption**: `retries > 0` matches callers.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "### LCD-3: Zero external dependencies\n\n"
        "- **Assumption**: Stdlib suffices for `src/lock.py`.\n"
        "- **If wrong**: Import failure surfaces immediately.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "## Impact Analysis\n\n"
        "| File | Change |\n"
        "| --- | --- |\n"
        "| `src/lock.py` | Update `acquire_lock` |\n\n"
        "## Shared Contract Impact\n\n"
        "None.\n\n"
        "## Integration Test Plan and Boundary Matrix\n\n"
        "Integration test roots: tests\n"
        f"Protected paths: .devtool/epic/{epic_slug}/bdd_scenarios.md\n"
        f"Integration results: {integration_cmd} -> build/demo.xml\n\n"
        "## Verification Environment\n\n"
        "- **Data Isolation**: tmp_path only.\n"
        "- **Forbidden Live Stores**: None.\n\n"
        "## Comprehensive BDD Scenario Coverage\n\n"
        "Covers `DEMO-HP-01` in [bdd_scenarios.md](bdd_scenarios.md).\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "1. [Task 01](task_01_lock_backoff.md) — Update `acquire_lock` (`DEMO-HP-01`).\n",
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD Scenarios: Demo\n\n"
        "## Table of Contents\n\n"
        "- [Happy Path](#happy-path)\n\n"
        "## Happy Path\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n",
        encoding="utf-8",
    )
    task_body = (
        "---\n"
        'id: "task_01_lock_backoff"\n'
        'status: "todo"\n'
        'priority: "high"\n'
        "assignee: null\n"
        f'epic: "{epic_slug}"\n'
        "dueDate: null\n"
        'created: "2026-12-17T10:00:00+07:00"\n'
        'modified: "2026-12-17T10:00:00+07:00"\n'
        "completedAt: null\n"
        'labels: ["lock"]\n'
        'order: "a01"\n'
        'review_tier: "full"\n'
        "---\n\n"
        "# Task 01: Lock Backoff\n\n"
        f"Epic: [{epic_slug}]({epic_slug}.md)\n\n"
        "## Requirement Analysis\n\n"
        "Keep `acquire_lock` deterministic while honoring `LCD-1`, `LCD-2`, and `LCD-3`.\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `src/lock.py`\n"
        "- `tests/test_demo_integration.py`\n\n"
        "Read-only context:\n"
        f"- `.devtool/epic/{epic_slug}/{epic_slug}.md`\n\n"
        "## Impact Analysis & Blast Radius\n\n"
        "- **Target Files & Symbols**:\n"
        "  - `src/lock.py`: `acquire_lock`\n\n"
        "## BDD Scenarios\n\n"
        "Covers: DEMO-HP-01\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| V1 | RED | `false` | exit 1 | — |\n"
        "| V2 | GREEN | `true` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check src/lock.py tests/test_demo_integration.py && mypy src/lock.py tests/test_demo_integration.py` | exit 0 | — |\n"
        "| V4 | TIER-C | `true` | exit 0; results build/demo.xml | — |\n\n"
        "## Stop and Report If\n\n"
        "- A path does not match.\n\n"
        "## Decisions Already Made\n\n"
        "- Keep `acquire_lock` in `src/lock.py` (`LCD-1`, `LCD-2`, `LCD-3`).\n\n"
        "## Definition of Done\n\n"
        "- [x] `acquire_lock` implemented (V2, V3, V4)\n"
    )
    (epic_dir / "task_01_lock_backoff.md").write_text(task_body, encoding="utf-8")
    (features_dir / "task_01_lock_backoff.md").write_text(
        task_body.replace(
            f"]({epic_slug}.md)", f"](../epic/{epic_slug}/{epic_slug}.md)"
        ),
        encoding="utf-8",
    )
    (repo / "build").mkdir(parents=True, exist_ok=True)
    (repo / "build" / "demo.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1">'
        '<testcase name="test_demo_hp_01" classname="test_demo_integration"/>'
        "</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Add epic artefacts")
    candidate_sha = _git(repo, env, "rev-parse", "HEAD")
    return repo, home_dir, base_sha, candidate_sha, env


def _run_rer_in_process(
    repo: Path,
    home_dir: Path,
    argv: list[str],
    *,
    bin_dir: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    env = _hermetic_env(home_dir, bin_dir=bin_dir, extra=extra_env)
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, env, clear=True),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            rc = int(rer.main(argv))
    finally:
        os.chdir(old_cwd)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _wait_for_file(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            try:
                if path.read_text(encoding="utf-8").strip():
                    return True
            except OSError:
                pass
        time.sleep(0.02)
    return False


def _wait_for_pid_file(path: Path, timeout: float = 5.0) -> int | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.is_file():
            try:
                raw = path.read_text(encoding="utf-8").strip()
            except OSError:
                raw = ""
            if raw.isdigit():
                return int(raw)
        time.sleep(0.02)
    return None


@pytest.fixture(scope="module")
def _ready_repo_template(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, str, str, tuple[int, str, str]]:
    """Build one immutable check_epic_readiness-passing repo template for fast per-test cloning."""
    tpl_root = tmp_path_factory.mktemp("erif_ready_template")
    repo, _home_dir, base_sha, candidate_sha, env = _init_ready_epic_repo(
        tpl_root, repo_name="template_repo"
    )
    readiness = subprocess.run(
        [
            sys.executable,
            str(REVIEW_SCRIPTS_DIR / "check_epic_readiness.py"),
            "demo_epic",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return repo, base_sha, candidate_sha, (0, readiness.stdout, readiness.stderr)


def _clone_ready_epic_repo(
    template: tuple[Path, str, str, tuple[int, str, str]],
    tmp_path: Path,
    *,
    repo_name: str = "repo",
) -> tuple[Path, Path, str, str, dict[str, str]]:
    tpl_repo, base_sha, candidate_sha, _readiness = template
    home_dir = tmp_path / f"home_{repo_name}"
    home_dir.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / repo_name
    shutil.copytree(tpl_repo, repo)
    return repo, home_dir, base_sha, candidate_sha, _hermetic_env(home_dir)


@contextlib.contextmanager
def _cached_readiness_and_quiet_heartbeat(
    readiness_result: tuple[int, str, str],
) -> Iterator[None]:
    """Reuse verified template readiness output and skip heartbeat git churn in non-precheck tests."""
    orig_run_gate = rer.run_gate

    def _fast_run_gate(
        label: str,
        command: list[str] | str,
        root: Path,
        timeout: int,
        shell: bool = False,
        **kwargs: Any,
    ) -> tuple[int, str, str]:
        if label == "check_epic_readiness.py":
            return readiness_result
        return orig_run_gate(label, command, root, timeout, shell=shell, **kwargs)

    with (
        mock.patch.object(rer, "run_gate", side_effect=_fast_run_gate),
        mock.patch.object(rer, "_emit_review_heartbeat", return_value=None),
    ):
        yield


# ---------------------------------------------------------------------------
# ERIF-HP-04: Detached review_worktree, target lock, record-decision, live log
# ---------------------------------------------------------------------------


def test_erif_hp_04_detached_worktree_survives_concurrent_source_commit_and_streams_live_log(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-HP-04] [Tier C - Integration] Pinned review_worktree isolates prechecks and execution from concurrent source commits, serializes same-target review and record-decision writers, and streams live_log_path."""
    repo, home_dir, _base_sha, candidate_sha, base_env = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_hp04"
    )
    repo2, home2, _base2, sha2, env2 = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_hp04_precheck"
    )
    bin_dir = tmp_path / "bin_hp04"
    obs_file = tmp_path / "cli_obs.json"
    obs_tmp_file = tmp_path / "cli_obs.json.tmp"
    started_flag = tmp_path / "cli_started.flag"
    started_tmp_flag = tmp_path / "cli_started.flag.tmp"
    release_flag = tmp_path / "release_cli.flag"

    _install_bin(
        bin_dir,
        "codex",
        f"""#!/bin/sh
cat >/dev/null
cwd=$(pwd -P)
head=$(git rev-parse HEAD)
printf '{{"cwd": "%s", "head": "%s"}}\\n' "$cwd" "$head" > {str(obs_tmp_file)!r}
mv -f {str(obs_tmp_file)!r} {str(obs_file)!r}
printf 'LIVE_STREAM_CHUNK_ALPHA\\n'
printf 'started' > {str(started_tmp_flag)!r}
mv -f {str(started_tmp_flag)!r} {str(started_flag)!r}
i=0
while [ ! -f {str(release_flag)!r} ] && [ "$i" -lt 400 ]; do
    sleep 0.02
    i=$((i + 1))
done
printf 'Position: approve\\n'
printf 'Strongest-Objection: none\\n'
printf 'Top-3-Risks:\\n'
printf '1. none\\n'
printf '[Minor] .devtool/epic/demo_epic/demo_epic.md:1 — minor wording note. Proposed: clarify\\n'
printf 'Verdict: PASS\\n'
""",
    )
    env = _hermetic_env(home_dir, bin_dir=bin_dir)

    def _run_primary_subprocess_flow() -> None:
        primary = subprocess.Popen(
            [
                sys.executable,
                str(EXT_REVIEW_SCRIPT),
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--cli",
                "codex",
            ],
            cwd=repo,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        record_proc: subprocess.Popen[str] | None = None
        try:
            assert _wait_for_file(started_flag, timeout=10.0), (
                f"fake codex never started; poll={primary.poll()}"
            )
            obs = json.loads(obs_file.read_text(encoding="utf-8"))
            expected_wt = (
                repo / ".worktrees" / f"demo_epic-review-{primary.pid}"
            ).resolve()
            assert Path(obs["cwd"]).resolve() == expected_wt, (
                f"expected detached review_worktree {expected_wt}, got {obs['cwd']}"
            )
            assert obs["head"] == candidate_sha

            # Live log chunks must be streamed to <source>/build/reviews/*.live.log while running
            live_deadline = time.monotonic() + 5.0
            live_logs: list[Path] = []
            live_text = ""
            while time.monotonic() < live_deadline:
                live_logs = list((repo / "build" / "reviews").glob("*.live.log"))
                if len(live_logs) == 1:
                    with contextlib.suppress(OSError):
                        live_text = live_logs[0].read_text(encoding="utf-8")
                    if "LIVE_STREAM_CHUNK_ALPHA" in live_text:
                        break
                time.sleep(0.02)
            assert len(live_logs) == 1, (
                f"expected 1 live log under source build/reviews, found {live_logs}"
            )
            assert "LIVE_STREAM_CHUNK_ALPHA" in live_text

            # Advance HEAD on the primary source checkout while review is in flight
            (repo / "README.md").write_text(
                "# Demo Repo\nConcurrent update\n", encoding="utf-8"
            )
            _git(repo, base_env, "add", "README.md")
            _git(repo, base_env, "commit", "-q", "-m", "Concurrent source commit")
            advanced_head = _git(repo, base_env, "rev-parse", "HEAD")
            assert advanced_head != candidate_sha

            # Start concurrent record-decision first so its startup/lock-wait overlaps with `dup`
            record_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(EXT_REVIEW_SCRIPT),
                    "record-decision",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--round",
                    "1",
                    "--finding",
                    "1",
                    "--decision",
                    "dismissed: verified under target lock",
                ],
                cwd=repo,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

            # Second concurrent same-target run must fail fast with exit 2
            dup = subprocess.run(
                [
                    sys.executable,
                    str(EXT_REVIEW_SCRIPT),
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "codex",
                ],
                cwd=repo,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=10,
            )
            assert dup.returncode == 2, (
                f"expected contention exit 2, got {dup.returncode}: {dup.stderr}"
            )
            assert "already running" in dup.stderr.lower()

            # Concurrent record-decision must still be blocked on the canonical target lock
            assert record_proc.poll() is None, (
                f"record-decision should block on canonical target lock while review is in flight; exited {record_proc.poll()}"
            )

            # Allow primary review to complete
            _write_atomic(release_flag, "go")
            out_p, err_p = primary.communicate(timeout=10)
            assert primary.returncode == 0, (
                f"primary failed ({primary.returncode}):\nOUT:{out_p}\nERR:{err_p}"
            )

            out_r, err_r = record_proc.communicate(timeout=10)
            assert record_proc.returncode == 0, (
                f"serialized record-decision failed ({record_proc.returncode}):\nOUT:{out_r}\nERR:{err_r}"
            )
        finally:
            _write_atomic(release_flag, "go")
            if primary.poll() is None:
                primary.kill()
                primary.wait(timeout=3)
            if record_proc is not None and record_proc.poll() is None:
                record_proc.kill()
                record_proc.wait(timeout=3)

        pr_path = repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
        assert pr_path.is_file()
        pr_text = pr_path.read_text(encoding="utf-8")
        assert "## Round 1" in pr_text
        assert f"- **SHA**: {candidate_sha}" in pr_text
        assert "dismissed: verified under target lock" in pr_text
        assert not expected_wt.exists(), (
            f"detached worktree {expected_wt} was not cleaned up"
        )
        assert list((repo / "build" / "reviews").glob("*.live.log")) == []

    # Overlap Part 1 (external subprocesses on repo) with Part 2 (in-process precheck spy on repo2)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        primary_future = executor.submit(_run_primary_subprocess_flow)

        # Also verify prechecks (check_epic_readiness.py) execute inside detached worktree pinned at sha
        seen_gate_roots: list[Path] = []
        orig_run_gate = rer.run_gate

        def _spy_run_gate(
            label: str,
            command: list[str] | str,
            root: Path,
            timeout: int,
            shell: bool = False,
            **kwargs: Any,
        ) -> tuple[int, str, str]:
            seen_gate_roots.append(root.resolve())
            # Mutate primary checkout during precheck; prompt/precheck must stay pinned to sha2
            (repo2 / "README.md").write_text(
                "# Mutated During Precheck\n", encoding="utf-8"
            )
            _git(repo2, env2, "add", "README.md")
            _git(repo2, env2, "commit", "-q", "-m", "Commit during precheck")
            return orig_run_gate(label, command, root, timeout, shell=shell, **kwargs)

        rer._binary_resolver_override = lambda _cli: "/fake/bin/codex"
        rer._quota_fetcher_override = lambda _cli, _prof=None: {}
        rer._launcher_override = lambda *_a, **_kw: (0, "Verdict: PASS\n", "")

        with mock.patch.object(rer, "run_gate", side_effect=_spy_run_gate):
            rc2, _o2, e2 = _run_rer_in_process(
                repo2,
                home2,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "codex",
                ],
            )
        assert rc2 == 0, e2
        assert len(seen_gate_roots) == 1
        expected_wt2 = (
            repo2 / ".worktrees" / f"demo_epic-review-{os.getpid()}"
        ).resolve()
        assert seen_gate_roots[0] == expected_wt2
        assert not expected_wt2.exists()
        pr2_text = (
            repo2 / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
        ).read_text(encoding="utf-8")
        assert f"- **SHA**: {sha2}" in pr2_text

        primary_future.result()


# ---------------------------------------------------------------------------
# ERIF-EC-03: Provider-aware invocation-attributed startup_idle_timeout
# ---------------------------------------------------------------------------


def test_erif_ec_03_invocation_attributed_startup_idle_timeout(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-EC-03] [Tier C - Integration] Invocation-attributed startup_idle_timeout kills silent streaming CLIs and frozen buffered claude/agy CLIs despite concurrent same-profile session activity while keeping active buffered CLIs alive."""
    # Verify BSD/POSIX `ps cputime=` parsing across macOS M:SS.xx, HH:MM:SS, and D-HH:MM:SS formats
    assert rer._parse_ps_cputime_seconds("0:00.01") == pytest.approx(0.01)
    assert rer._parse_ps_cputime_seconds("164:19.46") == pytest.approx(164 * 60 + 19.46)
    assert rer._parse_ps_cputime_seconds("01:02:03") == pytest.approx(3723.0)
    assert rer._parse_ps_cputime_seconds("1-02:03:04") == pytest.approx(
        86400 + 2 * 3600 + 3 * 60 + 4
    )
    assert rer._parse_ps_cputime_seconds("not-a-time") is None

    repo, home_dir, _base_sha, _sha, _env = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_ec03"
    )
    readiness_result = _ready_repo_template[3]
    bin_dir = tmp_path / "bin_ec03"

    # Verify the very first attributed agy brain/<conv_id>/ file write counts as progress vs pre-spawn baseline
    agy_home = home_dir / "antigravity_homes" / "prof1"
    agy_home.mkdir(parents=True, exist_ok=True)
    probe_cwd = tmp_path / "probe_unit_cwd"
    probe_cwd.mkdir(parents=True, exist_ok=True)
    probe_fn = rer._build_startup_liveness_probe(
        "agy", "prof1", probe_cwd, {"HOME": str(agy_home)}, home_dir
    )
    assert probe_fn is not None
    initial_probe_state = probe_fn.initial_state
    first_conv = (
        agy_home
        / ".gemini"
        / "antigravity"
        / "brain"
        / "first-write-conv"
        / "transcript.jsonl"
    )
    first_conv.parent.mkdir(parents=True, exist_ok=True)
    first_conv.write_text(
        json.dumps({"cwd": str(probe_cwd.resolve()), "step": 0}) + "\n",
        encoding="utf-8",
    )
    fake_proc = mock.Mock(pid=os.getpid())
    with mock.patch.object(rer, "_probe_pgid_cputime", return_value=None):
        first_sample = probe_fn(fake_proc)
    assert first_sample != initial_probe_state, (
        "first attributed brain/<conv_id>/ write must register as forward progress"
    )
    shutil.rmtree(first_conv.parent)

    # Background noise threads touching unrelated Claude project and unattributable same-profile AGY brain dir
    unrelated_claude = (
        home_dir / ".claude" / "projects" / "other-project" / "unrelated.jsonl"
    )
    unrelated_agy = (
        agy_home
        / ".gemini"
        / "antigravity"
        / "brain"
        / "unrelated-conv"
        / "transcript.jsonl"
    )
    unrelated_claude.parent.mkdir(parents=True, exist_ok=True)
    unrelated_agy.parent.mkdir(parents=True, exist_ok=True)
    stop_noise = threading.Event()

    def _touch_noise() -> None:
        tick = 0
        while not stop_noise.is_set():
            tick += 1
            for target in (unrelated_claude, unrelated_agy):
                target.write_text(
                    f'{{"tick": {tick}, "project": "unrelated"}}\n', encoding="utf-8"
                )
            stop_noise.wait(0.05)

    noise_thread = threading.Thread(target=_touch_noise, daemon=True)
    noise_thread.start()

    orig_exec_cand = rer._execute_candidate
    attempt_durations: list[float] = []

    def _timed_exec_candidate(*args: Any, **kwargs: Any) -> Any:
        started = time.monotonic()
        try:
            return orig_exec_cand(*args, **kwargs)
        finally:
            attempt_durations.append(time.monotonic() - started)

    try:
        with (
            _cached_readiness_and_quiet_heartbeat(readiness_result),
            mock.patch.object(
                rer, "_execute_candidate", side_effect=_timed_exec_candidate
            ),
        ):
            # 1. Silent eager-streaming codex stub (sleeps 2.5s with 0 bytes) -> killed well before sleep/idle_timeout
            _install_bin(
                bin_dir,
                "codex",
                "#!/bin/sh\nsleep 2.5 </dev/null\necho 'Verdict: PASS'\n",
            )
            rer._quota_fetcher_override = lambda _cli, _prof=None: {}
            attempt_durations.clear()
            rc_codex, _, err_codex = _run_rer_in_process(
                repo,
                home_dir,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "codex",
                    "--startup-idle-timeout",
                    "0.3",
                    "--idle-timeout",
                    "3.0",
                ],
                bin_dir=bin_dir,
            )
            assert rc_codex == 2, err_codex
            assert "startup_stall_timeout" in err_codex
            assert "timed out after 1800" not in err_codex
            assert len(attempt_durations) == 1
            assert attempt_durations[0] < 1.8, (
                f"silent codex attempt took {attempt_durations[0]:.2f}s"
            )
            codex_logs = sorted((repo / "build" / "reviews").glob("*_codex_*.raw.log"))
            assert len(codex_logs) >= 1
            assert "startup_stall_timeout" in codex_logs[-1].read_text(encoding="utf-8")

            # 2. Wedged buffered claude stub -> killed despite unrelated ~/.claude activity
            _install_bin(
                bin_dir,
                "claude",
                "#!/bin/sh\nsleep 2.5 </dev/null\necho 'Verdict: PASS'\n",
            )
            attempt_durations.clear()
            rc_claude_wedged, _, err_claude_wedged = _run_rer_in_process(
                repo,
                home_dir,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "claude",
                    "--startup-idle-timeout",
                    "0.3",
                    "--idle-timeout",
                    "3.0",
                ],
                bin_dir=bin_dir,
            )
            assert rc_claude_wedged == 2, err_claude_wedged
            assert "startup_stall_timeout" in err_claude_wedged
            assert len(attempt_durations) == 1
            assert attempt_durations[0] < 1.8, (
                f"wedged claude attempt took {attempt_durations[0]:.2f}s"
            )
            claude_logs = sorted(
                (repo / "build" / "reviews").glob("*_claude_*.raw.log")
            )
            assert len(claude_logs) >= 1
            assert "startup_stall_timeout" in claude_logs[-1].read_text(
                encoding="utf-8"
            )

            # 3. Wedged buffered agy stub -> killed despite unattributable same-profile brain activity
            _install_bin(
                bin_dir,
                "agy",
                "#!/bin/sh\nsleep 2.5 </dev/null\necho 'Verdict: PASS'\n",
            )
            attempt_durations.clear()
            rc_agy_wedged, _, err_agy_wedged = _run_rer_in_process(
                repo,
                home_dir,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "agy",
                    "--profile",
                    "prof1",
                    "--startup-idle-timeout",
                    "0.3",
                    "--idle-timeout",
                    "3.0",
                ],
                bin_dir=bin_dir,
                extra_env={"HOME": str(agy_home), "AGY_PROFILE": "prof1"},
            )
            assert rc_agy_wedged == 2, err_agy_wedged
            assert "startup_stall_timeout" in err_agy_wedged
            assert len(attempt_durations) == 1
            assert attempt_durations[0] < 1.8, (
                f"wedged agy attempt took {attempt_durations[0]:.2f}s"
            )
            agy_logs = sorted((repo / "build" / "reviews").glob("*_agy_*.raw.log"))
            assert len(agy_logs) >= 1
            assert "startup_stall_timeout" in agy_logs[-1].read_text(encoding="utf-8")

            # 4. Active buffered claude stub updating its own <encoded_exec_cwd> transcript every 0.15s
            #    over ~2.1s (> 1.5s startup_idle_timeout) with `ps` failing non-zero -> survives and exits 0
            bin_active = tmp_path / "bin_ec03_active"
            _install_bin(bin_active, "ps", "#!/bin/sh\nexit 1\n")
            _install_bin(
                bin_active,
                "claude",
                """#!/bin/sh
cat >/dev/null
cwd=$(pwd -P)
encoded=$(printf '%s' "$cwd" | sed 's/[^A-Za-z0-9]/-/g')
session="$HOME/.claude/projects/$encoded/session.jsonl"
mkdir -p "$(dirname "$session")"
i=0
while [ "$i" -lt 14 ]; do
    printf '{"step": %d}\\n' "$i" >> "$session"
    sleep 0.15
    i=$((i + 1))
done
printf 'Verdict: PASS\\n'
""",
            )
            attempt_durations.clear()
            rc_claude_ok, _, err_claude_ok = _run_rer_in_process(
                repo,
                home_dir,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "claude",
                    "--startup-idle-timeout",
                    "1.5",
                    "--idle-timeout",
                    "4.0",
                ],
                bin_dir=bin_active,
            )
            assert rc_claude_ok == 0, f"active buffered claude failed: {err_claude_ok}"
            assert len(attempt_durations) == 1 and attempt_durations[0] > 1.5, (
                f"expected active buffered claude to survive past 1.5s startup timeout, ran {attempt_durations}"
            )
            pr_file = repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
            pr_file.unlink(missing_ok=True)

            # 5. Active buffered agy stub updating its own exec_cwd-referencing brain/<own_conv>/ transcript
            #    every 0.15s over ~2.1s (> 1.5s startup_idle_timeout) with `ps` failing non-zero -> survives and exits 0
            _install_bin(
                bin_active,
                "agy",
                """#!/bin/sh
cat >/dev/null
cwd=$(pwd -P)
conv="$HOME/.gemini/antigravity/brain/own-conv/transcript.jsonl"
mkdir -p "$(dirname "$conv")"
i=0
while [ "$i" -lt 14 ]; do
    printf '{"cwd": "%s", "step": %d}\\n' "$cwd" "$i" >> "$conv"
    sleep 0.15
    i=$((i + 1))
done
printf 'Verdict: PASS\\n'
""",
            )
            attempt_durations.clear()
            rc_agy_ok, _, err_agy_ok = _run_rer_in_process(
                repo,
                home_dir,
                [
                    "run",
                    "--kind",
                    "principal",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    "HEAD^",
                    "--cli",
                    "agy",
                    "--profile",
                    "prof1",
                    "--startup-idle-timeout",
                    "1.5",
                    "--idle-timeout",
                    "4.0",
                ],
                bin_dir=bin_active,
                extra_env={"HOME": str(agy_home), "AGY_PROFILE": "prof1"},
            )
            assert rc_agy_ok == 0, f"active buffered agy failed: {err_agy_ok}"
            assert len(attempt_durations) == 1 and attempt_durations[0] > 1.5, (
                f"expected active buffered agy to survive past 1.5s startup timeout, ran {attempt_durations}"
            )
    finally:
        stop_noise.set()
        noise_thread.join(timeout=2.0)


# ---------------------------------------------------------------------------
# ERIF-ST-01: Rogue tree_modified rotation under --auto-quota vs single-CLI exit 2
# ---------------------------------------------------------------------------


def test_erif_st_01_rogue_tree_modified_rotates_under_auto_quota_and_fails_single_cli(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-ST-01] [Tier C - Integration] Rogue tree_modified candidate (including staged edits and commits) rotates cleanly under --auto-quota and fails closed exit 2 in single-CLI mode while keeping source_wt clean."""
    repo, home_dir, _base_sha, candidate_sha, env = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_st01"
    )
    readiness_result = _ready_repo_template[3]
    bin_dir = tmp_path / "bin_st01"

    # Fake claude creates :memory:/, DEMO-created.txt, and stages an edit via git add
    _install_bin(
        bin_dir,
        "claude",
        """#!/bin/sh
cat >/dev/null
mkdir -p ':memory:'
printf 'rogue\\n' > ':memory:/scratch.db'
printf 'rogue\\n' > DEMO-created.txt
printf '# Staged Rogue Edit\\n' > README.md
git add README.md
printf 'Verdict: PASS\\n'
""",
    )
    # Fake codex asserts byte-clean working tree and index pinned at candidate_sha
    _install_bin(
        bin_dir,
        "codex",
        f"""#!/bin/sh
cat >/dev/null
status=$(git status --porcelain -uall)
head=$(git rev-parse HEAD)
if [ -n "$status" ] || [ "$head" != "{candidate_sha}" ] || [ -e ':memory:' ] || [ -e DEMO-created.txt ]; then
    printf 'DIRTY WORKTREE: status=%s head=%s\\n' "$status" "$head" >&2
    exit 1
fi
printf 'Verdict: PASS\\n'
""",
    )

    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }

    with _cached_readiness_and_quiet_heartbeat(readiness_result):
        # 1. Single-CLI mode fails closed with exit 2 and leaves source checkout completely clean
        rc_single, _, err_single = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--cli",
                "claude",
            ],
            bin_dir=bin_dir,
        )
        assert rc_single == 2, err_single
        assert "reviewer modified working tree" in err_single
        raw_logs = sorted((repo / "build" / "reviews").glob("*_attempt1_*.raw.log"))
        assert len(raw_logs) == 1
        assert "DEMO-created.txt" in raw_logs[0].read_text(encoding="utf-8")
        assert not (repo / "DEMO-created.txt").exists()
        assert not (repo / ":memory:").exists()
        assert _git(repo, env, "status", "--porcelain") == ""

        # 2. --auto-quota resets detached worktree and rotates cleanly to codex
        rc_auto, _, err_auto = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--auto-quota",
                "--provider-priority",
                "claude,codex",
            ],
            bin_dir=bin_dir,
        )
    assert rc_auto == 0, err_auto
    pr_text = (
        repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
    ).read_text(encoding="utf-8")
    assert "claude/default: SKIPPED (tree modified:" in pr_text
    assert "- **CLI**: codex" in pr_text
    assert not (repo / "DEMO-created.txt").exists()
    assert not (repo / ":memory:").exists()


# ---------------------------------------------------------------------------
# ERIF-ST-02: Runtime OAuth refresh + structured AGY_ERROR vs 12-line prose essay
# ---------------------------------------------------------------------------


def test_erif_st_02_oauth_refresh_and_agy_error_rotate_while_prose_essay_fails_closed(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-ST-02] [Tier C - Integration] Runtime OAuth refresh failure and structured AGY_ERROR banners rotate under --auto-quota while 12-line 429 prose essay stays bad_review exit 2."""
    repo, home_dir, _base_sha, _sha, _env = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_st02"
    )
    readiness_result = _ready_repo_template[3]
    _seed_pool(home_dir, [("p1", 1)])

    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False
    rer._quota_fetcher_override = lambda cli, _prof=None: (
        {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.85},
            "gemini5h": {"fraction": 0.85},
        }
        if cli == "agy"
        else {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.85},
            "geminiWeekly": {"fraction": 0.85},
        }
    )

    launched: list[tuple[str, str | None]] = []

    def _fake_launcher(
        argv: list[str], *, profile: str | None, **_kw: Any
    ) -> tuple[int, str, str]:
        prov = "agy" if argv[0] in ("zsh", "agy") else argv[0]
        launched.append((prov, profile))
        if prov == "claude":
            return (
                1,
                "Error: Failed to authenticate: OAuth session expired and could not be refreshed\n",
                "",
            )
        if prov == "agy" and profile == "p1":
            return (
                0,
                "AGY_ERROR: Rate limit / quota exhausted for model\n",
                "",
            )
        if prov == "codex":
            return (0, "Verdict: PASS\n", "")
        raise AssertionError(f"Unexpected candidate: {argv} ({profile})")

    rer._launcher_override = _fake_launcher

    with _cached_readiness_and_quiet_heartbeat(readiness_result):
        rc_rot, _, err_rot = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--auto-quota",
                "--provider-priority",
                "claude,agy,codex",
            ],
        )
        assert rc_rot == 0, err_rot
        assert launched == [("claude", "default"), ("agy", "p1"), ("codex", "default")]
        pr_text = (
            repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
        ).read_text(encoding="utf-8")
        assert "- **CLI**: codex" in pr_text
        assert "claude/default: FAILED at runtime (auth:" in pr_text
        assert "1 agy pool profile (1 quota)" in pr_text
        assert "agy/p1" not in pr_text
        candidate_logs = list((repo / "build" / "reviews").glob("*.candidates.log"))
        assert len(candidate_logs) == 1
        assert any(
            line.startswith("agy/p1: FAILED at runtime (quota:")
            for line in candidate_logs[0].read_text(encoding="utf-8").splitlines()
        )

        # Separate 12-line architectural prose essay mentioning HTTP 429 RESOURCE_EXHAUSTED -> bad_review exit 2
        prose_essay = "\n".join(
            f"Line {i}: Architectural review discussing HTTP 429 RESOURCE_EXHAUSTED backoff strategy."
            for i in range(1, 13)
        )
        cls_essay = rer.classify_review_attempt(1, prose_essay, "", [])
        assert cls_essay.kind == "bad_review"

        (repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md").unlink()
        rer._launcher_override = lambda *_a, **_kw: (1, prose_essay, "")
        rc_essay, _, _ = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--cli",
                "codex",
            ],
        )
    assert rc_essay == 2
    assert not (
        repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
    ).exists()


@pytest.mark.parametrize(
    ("argv", "host_marker", "restored"),
    [
        (["claude", "-p"], ".claude", True),
        (["claude", "-p"], ".claude.json", True),
        (["codex", "exec"], ".codex", True),
        (["kiro-cli", "chat"], ".local/share/kiro-cli", True),
        (["claude", "-p"], ".codex", False),
        (["codex", "exec"], ".claude", False),
        (["agy", "--sandbox"], ".claude", False),
    ],
)
def test_build_child_env_restores_host_home_only_for_host_credentialed_clis(
    tmp_path: Path, argv: list[str], host_marker: str, restored: bool
) -> None:
    """Obs 2447: claude/codex/kiro reviewers read host credentials; agy keeps its profile HOME."""
    (tmp_path / host_marker).mkdir(parents=True)
    isolated_home = tmp_path / "antigravity_homes" / "p1"

    child_env = rer._build_child_env(argv, base_env={"HOME": str(isolated_home)})

    assert child_env["HOME"] == str(tmp_path if restored else isolated_home)
    assert child_env["D3NEXUS_EXTERNAL_REVIEW"] == "1"


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_claude_oauth_expiry_without_error_prefix_is_profile_unusable(
    stream: str,
) -> None:
    """Obs 2446: the bare Claude CLI OAuth-expiry line rotates the candidate instead of halting."""
    line = "Failed to authenticate: OAuth session expired and could not be refreshed"
    out, err = (line, "") if stream == "stdout" else ("", line)

    cls = rer.classify_review_attempt(1, out, err, [])

    assert (cls.kind, cls.category) == ("profile_unusable", "auth")


# ---------------------------------------------------------------------------
# ERIF-AR-02: SIGTERM/SIGHUP guard, pre-allocated owner_id release, PGID SIGKILL
# ---------------------------------------------------------------------------


def _run_signal_window_case(
    template: tuple[Path, str, str, tuple[int, str, str]],
    tmp_path: Path,
    window: str,
    sig: signal.Signals,
) -> None:
    repo, home_dir, _base_sha, _sha, _env = _clone_ready_epic_repo(
        template, tmp_path, repo_name=f"repo_ar02_{window}"
    )
    _seed_pool(home_dir, [("prof_sig", 1)])
    ready_file = tmp_path / f"ready_{window}.flag"
    gc_pid_file = tmp_path / f"grandchild_{window}.pid"
    bin_dir = tmp_path / f"bin_ar02_{window}"

    if window == "spawn":
        gc_tmp_file = tmp_path / f"grandchild_{window}.pid.tmp"
        ready_tmp_file = tmp_path / f"ready_{window}.flag.tmp"
        gc_script = (
            "import os, pathlib, signal, time; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            f"tmp = pathlib.Path({str(gc_tmp_file)!r}); "
            "tmp.write_text(str(os.getpid()), encoding='utf-8'); "
            f"os.replace(tmp, {str(gc_pid_file)!r}); "
            "time.sleep(30)"
        )
        _install_bin(
            bin_dir,
            "agy",
            f"""#!{sys.executable}
import os, pathlib, subprocess, sys, time
_ = sys.stdin.read()
gc_pid_path = pathlib.Path({str(gc_pid_file)!r})
gc = subprocess.Popen([sys.executable, "-c", {gc_script!r}])
deadline = time.monotonic() + 8.0
while not gc_pid_path.is_file() and gc.poll() is None and time.monotonic() < deadline:
    time.sleep(0.01)
ready_tmp = pathlib.Path({str(ready_tmp_file)!r})
ready_tmp.write_text("ready", encoding="utf-8")
os.replace(ready_tmp, {str(ready_file)!r})
time.sleep(30)
""",
        )
    else:
        _install_bin(bin_dir, "agy", f"#!{sys.executable}\nprint('Verdict: PASS')\n")

    # Harness script runs run_external_review.main() with isolated quota/host settings and window hook
    harness = tmp_path / f"harness_{window}.py"
    harness.write_text(
        f"""import os, pathlib, sys, time
sys.path.insert(0, {str(SCRIPTS_DIR)!r})
sys.path.insert(0, {str(REVIEW_SCRIPTS_DIR)!r})
import agy_profile_pool as pool
import run_external_review as rer

def _write_atomic(target: str, text: str) -> None:
    tmp = pathlib.Path(target + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, target)

rer._quota_fetcher_override = lambda _cli, _prof=None: {{
    "status": "ACTIVE",
    "hasArgon": True,
    "availableModels": ["gemini-4-argon-high"],
    "argonWeekly": {{"fraction": 0.90}},
    "gemini5h": {{"fraction": 0.90}},
}}
rer._resident_probe_override = lambda _prof: False
rer._preflight_override = lambda: True

if {window!r} == "mid_acquire":
    orig_acquire = pool.acquire
    def _hooked_acquire(*args, **kwargs):
        acq = orig_acquire(*args, **kwargs)
        _write_atomic({str(ready_file)!r}, acq.owner_id)
        time.sleep(30)
        return acq
    pool.acquire = _hooked_acquire
elif {window!r} == "pre_spawn":
    orig_delta = rer.delta_round_context
    calls = [0]
    def _hooked_delta(*args, **kwargs):
        calls[0] += 1
        if calls[0] >= 2:
            _write_atomic({str(ready_file)!r}, "ready")
            time.sleep(30)
        return orig_delta(*args, **kwargs)
    rer.delta_round_context = _hooked_delta

sys.exit(
    rer.main(
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "agy",
        ]
    )
)
""",
        encoding="utf-8",
    )

    prof_home = home_dir / "antigravity_homes" / "prof_sig"
    env = _hermetic_env(
        home_dir,
        bin_dir=bin_dir,
        extra={"HOME": str(prof_home), "AGY_PROFILE": "prof_sig"},
    )
    proc = subprocess.Popen(
        [sys.executable, str(harness)],
        cwd=repo,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    gc_pid: int | None = None
    try:
        assert _wait_for_file(ready_file, timeout=12.0), (
            f"[{window}] runner never reached interruption window; poll={proc.poll()} stderr={proc.stderr.read() if proc.stderr and proc.poll() is not None else ''}"
        )
        if window == "spawn":
            gc_pid = _wait_for_pid_file(gc_pid_file, timeout=8.0)
            assert gc_pid is not None, (
                f"[{window}] grandchild PID file {gc_pid_file} never populated; poll={proc.poll()}"
            )
        # Confirm active lease exists BEFORE signaling
        leases_path = pool.leases_file_path(home_dir)
        assert leases_path.is_file()
        before_doc = json.loads(leases_path.read_text(encoding="utf-8"))
        assert len(before_doc["profiles"]["prof_sig"]["leases"]) == 1

        os.kill(proc.pid, sig)
        _out, err = proc.communicate(timeout=10)
    finally:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=3)

    expected_rc = 128 + int(sig)
    assert proc.returncode == expected_rc, (
        f"[{window}] expected exit {expected_rc}, got {proc.returncode}; stderr={err}"
    )
    after_doc = json.loads(pool.leases_file_path(home_dir).read_text(encoding="utf-8"))
    assert after_doc["profiles"]["prof_sig"]["leases"] == [], (
        f"[{window}] leaked lease: {after_doc}"
    )
    expected_wt = repo / ".worktrees" / f"demo_epic-review-{proc.pid}"
    assert not expected_wt.exists(), f"[{window}] leaked review_worktree {expected_wt}"

    if window == "spawn":
        assert gc_pid is not None
        deadline = time.monotonic() + 2.0
        alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(gc_pid, 0)
            except ProcessLookupError:
                alive = False
                break
            time.sleep(0.03)
        assert not alive, f"SIG_IGN grandchild PID {gc_pid} survived SIGTERM teardown"


def _run_direct_pgid_sigkill_case(tmp_path: Path) -> None:
    gc_pid_file = tmp_path / "direct_gc.pid"
    gc_tmp_file = tmp_path / "direct_gc.pid.tmp"
    gc_script = (
        "import os, pathlib, signal, time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        f"tmp = pathlib.Path({str(gc_tmp_file)!r}); "
        "tmp.write_text(str(os.getpid()), encoding='utf-8'); "
        f"os.replace(tmp, {str(gc_pid_file)!r}); "
        "time.sleep(30)"
    )
    wrapper_script = (
        "import signal, subprocess, sys, time\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
        f"subprocess.Popen([sys.executable, '-c', {gc_script!r}])\n"
        "time.sleep(30)\n"
    )
    wrapper = subprocess.Popen(
        [sys.executable, "-c", wrapper_script],
        start_new_session=True,
    )
    pgid = os.getpgid(wrapper.pid)
    try:
        gc_pid = _wait_for_pid_file(gc_pid_file, timeout=8.0)
        assert gc_pid is not None, (
            f"direct grandchild PID file {gc_pid_file} never populated; "
            f"wrapper poll={wrapper.poll()}"
        )
        rer._terminate_process_group(wrapper)
        assert wrapper.poll() is not None
        assert rer._pgid_is_alive(pgid) is False
        with pytest.raises(ProcessLookupError):
            os.kill(gc_pid, 0)
    finally:
        with contextlib.suppress(OSError):
            os.killpg(pgid, signal.SIGKILL)


def test_erif_ar_02_signal_guard_lease_release_and_pgid_sigkill_reaping(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-AR-02] [Tier C - Integration] SIGTERM/SIGHUP signal guard, pre-allocated owner_id lease try/finally, and _terminate_process_group reap SIG_IGN grandchildren, release agy pool leases across mid-acquire, pre-spawn, and spawn windows, and delete review_worktree."""
    # Run the 3 independent signal-window subprocesses + direct PGID SIGKILL reaping concurrently
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(
                _run_signal_window_case,
                _ready_repo_template,
                tmp_path,
                "mid_acquire",
                signal.SIGTERM,
            ),
            executor.submit(
                _run_signal_window_case,
                _ready_repo_template,
                tmp_path,
                "pre_spawn",
                signal.SIGHUP,
            ),
            executor.submit(
                _run_signal_window_case,
                _ready_repo_template,
                tmp_path,
                "spawn",
                signal.SIGTERM,
            ),
            executor.submit(_run_direct_pgid_sigkill_case, tmp_path),
        ]
        for fut in futures:
            fut.result()


# ---------------------------------------------------------------------------
# ERIF-FR-03: Dirty-file stderr list & zero-candidate preflight with reset hints
# ---------------------------------------------------------------------------


def test_erif_fr_03_dirty_file_list_and_zero_candidate_preflight_with_reset_hints(
    tmp_path: Path,
    _ready_repo_template: tuple[Path, str, str, tuple[int, str, str]],
) -> None:
    """[ERIF-FR-03] [Tier C - Integration] Dirty tree lists every blocking file on exit 2 and zero-candidate preflight exits 3 with quota reset times without mutating leases or running prechecks."""
    marker_rel = "build/precheck_ran.marker"
    precheck_cmd = (
        f'python3 -c "import pathlib; pathlib.Path({marker_rel!r}).parent.mkdir(parents=True, exist_ok=True); '
        f"pathlib.Path({marker_rel!r}).write_text('ran')\""
    )
    repo, home_dir, base_sha, _sha, env = _clone_ready_epic_repo(
        _ready_repo_template, tmp_path, repo_name="repo_fr03"
    )
    hld_path = repo / ".devtool" / "epic" / "demo_epic" / "demo_epic.md"
    hld_path.write_text(
        hld_path.read_text(encoding="utf-8").replace(
            "Integration results: true -> build/demo.xml",
            f"Integration results: {precheck_cmd} -> build/demo.xml",
        ),
        encoding="utf-8",
    )
    _git(repo, env, "add", str(hld_path.relative_to(repo)))
    _git(repo, env, "commit", "-q", "-m", "Configure precheck marker command")
    _seed_pool(home_dir, [("p1", 1)])
    leases_path = pool.leases_file_path(home_dir)
    initial_leases = json.dumps({"schema_version": 1, "profiles": {}}, indent=2) + "\n"
    leases_path.write_text(initial_leases, encoding="utf-8")

    # Verify append-only .devtool/GATE_LEDGER.md exemption in blocking_changes
    ledger_path = repo / ".devtool" / "GATE_LEDGER.md"
    ledger_path.write_text(
        "# Gate Ledger\n\n"
        "| Timestamp | Epic | Gate | SHA | Actor | Note |\n"
        "|---|---|---|---|---|---|\n"
        "| 2026-12-17T10:00:00Z | demo_epic | 1 | abc1234 | user | Approved |\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", ".devtool/GATE_LEDGER.md")
    _git(repo, env, "commit", "-q", "-m", "Add gate ledger")
    ledger_path.write_text(
        ledger_path.read_text(encoding="utf-8")
        + "| 2026-12-17T11:00:00Z | demo_epic | 2 | def5678 | user | Approved |\n",
        encoding="utf-8",
    )
    assert rer.blocking_changes(repo, "demo_epic") == []
    _git(repo, env, "checkout", "--", ".devtool/GATE_LEDGER.md")

    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._quota_fetcher_override = lambda cli, _prof=None: (
        {
            "status": "NEED_LOGIN",
            "gemini5h": {"fraction": 0.0, "unavailable": True},
            "geminiWeekly": {"fraction": 0.0, "unavailable": True},
        }
        if cli == "claude"
        else {
            "status": "ACTIVE",
            "gemini5h": {
                "fraction": 0.04,
                "resetTimeLocal": "15:00",
                "countdown": "2h 10m",
            },
            "geminiWeekly": {"fraction": 0.60},
        }
    )

    # 1. Dirty tree run lists every blocking file on stderr and exits 2
    (repo / "README.md").write_text("# Dirty edit\n", encoding="utf-8")
    (repo / "notes.tmp").write_text("untracked scratch\n", encoding="utf-8")
    rc_dirty, _, err_dirty = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--epic-dir",
            "demo_epic",
            "--base",
            base_sha,
            "--auto-quota",
            "--provider-priority",
            "claude,codex",
        ],
    )
    assert rc_dirty == 2
    assert "commit or stash your changes before a review:" in err_dirty
    assert "README.md" in err_dirty
    assert "notes.tmp" in err_dirty

    # Clean up dirty files for clean-tree preflight test
    _git(repo, env, "checkout", "--", "README.md")
    (repo / "notes.tmp").unlink()

    # 2. Clean-tree exhausted run exits 3 before prechecks without mutating leases or review files
    rc_preflight, _, err_preflight = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--epic-dir",
            "demo_epic",
            "--base",
            base_sha,
            "--auto-quota",
            "--provider-priority",
            "claude,codex",
        ],
    )
    assert rc_preflight == 3, err_preflight
    assert not (repo / marker_rel).exists(), (
        "precheck ran despite 0 eligible candidates"
    )
    assert leases_path.read_text(encoding="utf-8") == initial_leases
    assert not (
        repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
    ).exists()
    assert not (repo / ".devtool" / "epic" / "demo_epic" / "review_results.md").exists()
    assert not (repo / ".devtool" / "state" / "review_runtime.json").exists()

    codex_lines = [
        ln
        for ln in err_preflight.splitlines()
        if "codex/default: SKIPPED (quota:" in ln
    ]
    assert len(codex_lines) == 1, f"expected codex quota skip line in:\n{err_preflight}"
    assert "resets=15:00 (2h 10m)" in codex_lines[0]

    claude_lines = [
        ln
        for ln in err_preflight.splitlines()
        if "claude/default: SKIPPED (account status=NEED_LOGIN)" in ln
    ]
    assert len(claude_lines) == 1, (
        f"expected claude NEED_LOGIN skip line in:\n{err_preflight}"
    )
    assert "quota" not in claude_lines[0].lower()


# ---------------------------------------------------------------------------
# Round 1 Regressions: Immutable base/commits, --doc snapshot mapping, KeyboardInterrupt reaping
# ---------------------------------------------------------------------------


def test_immutable_base_and_commit_range_survive_concurrent_branch_advancement(
    tmp_path: Path,
) -> None:
    """Mutable --base / --commits refs are resolved to immutable SHAs at candidate capture."""
    write_xml_cmd = (
        'python3 -c "import pathlib; '
        "p = pathlib.Path('build/demo.xml'); p.parent.mkdir(parents=True, exist_ok=True); "
        'p.write_text(\'<testsuite><testcase name=\\"test_demo_hp_01\\" '
        'classname=\\"tests.test_demo_integration\\"/></testsuite>\')"'
    )
    repo, home_dir, base_sha, _initial_sha, env = _init_ready_epic_repo(
        tmp_path,
        repo_name="immut_base_repo",
        integration_cmd=write_xml_cmd,
    )
    # Create a feature branch with a real src/lock.py diff while resetting main back to base_sha
    _git(repo, env, "checkout", "-q", "-b", "feat/erif")
    _git(repo, env, "branch", "-f", "main", base_sha)
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(retries: int = 2) -> bool:\n    return retries > 0\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "src/lock.py")
    _git(repo, env, "commit", "-q", "-m", "Update acquire_lock default retries")
    candidate_sha = _git(repo, env, "rev-parse", "HEAD")

    assert (
        rer._resolve_immutable_commit_spec(repo, base_sha, candidate_sha, "main...HEAD")
        == f"{base_sha}...{candidate_sha}"
    )
    assert (
        rer._resolve_immutable_commit_spec(repo, base_sha, candidate_sha, "main..HEAD")
        == f"{base_sha}..{candidate_sha}"
    )

    bin_dir = tmp_path / "immut_bin"
    prompt_file = tmp_path / "immut_prompt.txt"
    _install_bin(
        bin_dir,
        "codex",
        f"""#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({str(prompt_file)!r}).write_text(sys.stdin.read(), encoding="utf-8")
sys.stdout.write(
    "Position: approve\\n"
    "Strongest-Objection: none\\n"
    "Top-3-Risks:\\n"
    "1. none\\n"
    "Verdict: PASS\\n"
)
""",
    )
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }

    # Advance mutable `main` to candidate_sha DURING collect_facts (after candidate capture)
    real_collect_facts = rer.collect_facts

    def _advancing_collect_facts(*cf_args: Any, **cf_kwargs: Any) -> tuple[str, str]:
        _git(repo, env, "update-ref", "refs/heads/main", candidate_sha)
        return real_collect_facts(*cf_args, **cf_kwargs)

    with mock.patch.object(rer, "collect_facts", side_effect=_advancing_collect_facts):
        rc, _out, err = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--epic-dir",
                "demo_epic",
                "--base",
                "main",
                "--cli",
                "codex",
                "--no-receipt-check",
            ],
            bin_dir=bin_dir,
        )

    assert rc == 0, err
    prompt_text = prompt_file.read_text(encoding="utf-8")
    assert f"Base the epic branched from: `{base_sha}`" in prompt_text
    assert "diff --git a/src/lock.py b/src/lock.py" in prompt_text
    assert "Non-Interactive Empty-Diff Notice" not in prompt_text

    # Recorded round header preserves the user-supplied --base ref label
    recorded = (
        repo / ".devtool" / "epic" / "demo_epic" / "review_results.md"
    ).read_text(encoding="utf-8")
    assert "- **Base**: main" in recorded

    # Also verify ad-hoc --commits main...HEAD survives concurrent main advancement
    _git(repo, env, "add", ".devtool/epic/demo_epic/review_results.md")
    _git(repo, env, "commit", "-q", "-m", "Record review")
    adhoc_head = _git(repo, env, "rev-parse", "HEAD")
    _git(repo, env, "branch", "-f", "main", base_sha)

    adhoc_prompt = tmp_path / "adhoc_immut_prompt.txt"
    _install_bin(
        bin_dir,
        "codex",
        f"""#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({str(adhoc_prompt)!r}).write_text(sys.stdin.read(), encoding="utf-8")
sys.stdout.write(
    "Position: approve\\n"
    "Strongest-Objection: none\\n"
    "Top-3-Risks:\\n"
    "1. none\\n"
    "Verdict: PASS\\n"
)
""",
    )
    real_adhoc = rer.run_adhoc_code

    def _advancing_adhoc(*a_args: Any, **a_kwargs: Any) -> int:
        _git(repo, env, "update-ref", "refs/heads/main", adhoc_head)
        return int(real_adhoc(*a_args, **a_kwargs))

    with mock.patch.object(rer, "run_adhoc_code", side_effect=_advancing_adhoc):
        rc_adhoc, _o_adhoc, e_adhoc = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--base",
                "main",
                "--commits",
                "main...HEAD",
                "--cli",
                "codex",
            ],
            bin_dir=bin_dir,
        )

    assert rc_adhoc == 0, e_adhoc
    adhoc_text = adhoc_prompt.read_text(encoding="utf-8")
    assert f"{base_sha}...{adhoc_head}" in adhoc_text
    assert "diff --git a/src/lock.py b/src/lock.py" in adhoc_text


def test_principal_doc_maps_repo_local_absolute_path_and_snapshots_external_doc(
    tmp_path: Path,
) -> None:
    """Absolute repo-local --doc maps onto snapshot_root (fail-closed if absent); external --doc is snapshotted once."""
    repo, home_dir, base_sha, _candidate_sha, env = _init_ready_epic_repo(
        tmp_path, repo_name="doc_snap_repo"
    )
    docs_dir = repo / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    spec_file = docs_dir / "spec.md"
    spec_file.write_text("# Committed Spec v1\n\nSafe content.\n", encoding="utf-8")
    _git(repo, env, "add", "docs/spec.md")
    _git(repo, env, "commit", "-q", "-m", "Commit docs/spec.md")
    committed_sha = _git(repo, env, "rev-parse", "HEAD")

    # (a) Direct run_principal_doc with absolute repo-local path and missing snapshot fails closed exit 2
    args_missing = argparse.Namespace(
        doc=str(spec_file),
        base=base_sha,
        cli="codex",
        model=None,
        thinking_level=None,
        auto_quota=False,
        profile=None,
        timeout=30,
        kind="principal",
    )
    missing_snap = tmp_path / "nonexistent_snapshot_dir"
    err_buf = io.StringIO()
    with contextlib.redirect_stderr(err_buf):
        rc_missing = rer.run_principal_doc(
            repo,
            args_missing,
            committed_sha,
            snapshot_root=missing_snap,
            base_sha=base_sha,
        )
    assert rc_missing == 2
    assert "does not exist" in err_buf.getvalue()

    # (b) Repo-local absolute path reads committed snapshot bytes, NOT uncommitted source_root edits
    snap_dir = tmp_path / "manual_snapshot"
    shutil.copytree(repo, snap_dir)
    spec_file.write_text(
        "# UNCOMMITTED SOURCE EDIT\n\nMust never leak.\n", encoding="utf-8"
    )

    bin_dir = tmp_path / "doc_bin"
    doc_prompt_file = tmp_path / "doc_local_prompt.txt"
    _install_bin(
        bin_dir,
        "codex",
        f"""#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({str(doc_prompt_file)!r}).write_text(sys.stdin.read(), encoding="utf-8")
sys.stdout.write(
    "Position: approve\\n"
    "Strongest-Objection: none\\n"
    "Top-3-Risks:\\n"
    "1. none\\n"
    "Verdict: PASS\\n"
)
""",
    )
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }
    env_doc = _hermetic_env(home_dir, bin_dir=bin_dir)
    with mock.patch.dict(os.environ, env_doc, clear=True):
        rc_local = rer.run_principal_doc(
            repo,
            args_missing,
            committed_sha,
            snapshot_root=snap_dir,
            base_sha=base_sha,
        )
    assert rc_local == 0
    local_prompt = doc_prompt_file.read_text(encoding="utf-8")
    assert "# Committed Spec v1" in local_prompt
    assert "UNCOMMITTED SOURCE EDIT" not in local_prompt
    assert "- `docs/spec.md`" in local_prompt

    # Restore clean repo tree before external doc test
    _git(repo, env, "checkout", "--", "docs/spec.md")

    # (c) External --doc outside repo is snapshotted once before candidate execution
    ext_doc = tmp_path / "external_rfc.md"
    ext_doc.write_text(
        "# External RFC Snapshot v1\n\nOriginal body.\n", encoding="utf-8"
    )
    # Claude starts in the sandbox, so its stub writes into the cache folder of its CLI; Codex has no sandbox
    # and is the stub that changes a document outside its copy.
    claude_cache = home_dir / "Library" / "Caches" / "claude-cli-nodejs"
    claude_cache.mkdir(parents=True, exist_ok=True)
    ext_prompt_2 = claude_cache / "ext_prompt_2.txt"

    _install_bin(
        bin_dir,
        "codex",
        f"""#!/usr/bin/env python3
import pathlib, sys
# Mutate external source doc mid-review and fail with quota error so failover runs claude
pathlib.Path({str(ext_doc)!r}).write_text(
    "# MUTATED EXTERNAL v2\\n\\nTampered mid-review.\\n", encoding="utf-8"
)
sys.stderr.write("Error: rate limit exceeded (429)\\n")
sys.exit(1)
""",
    )
    _install_bin(
        bin_dir,
        "claude",
        f"""#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({str(ext_prompt_2)!r}).write_text(sys.stdin.read(), encoding="utf-8")
sys.stdout.write(
    "Position: approve\\n"
    "Strongest-Objection: none\\n"
    "Top-3-Risks:\\n"
    "1. none\\n"
    "Verdict: PASS\\n"
)
""",
    )
    rc_ext, _o_ext, e_ext = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--doc",
            str(ext_doc),
            "--base",
            base_sha,
            "--auto-quota",
            "--provider-priority",
            "codex,claude",
        ],
        bin_dir=bin_dir,
    )
    assert rc_ext == 0, e_ext
    ext_text = ext_prompt_2.read_text(encoding="utf-8")
    assert "# External RFC Snapshot v1" in ext_text
    assert "MUTATED EXTERNAL v2" not in ext_text


def test_keyboard_interrupt_reaps_child_process_group_in_execute_and_spawn_managed(
    tmp_path: Path,
) -> None:
    """KeyboardInterrupt unwinding terminates and reaps child + grandchild before clearing holder."""

    def _run_interrupt_case(use_spawn_managed: bool, tag: str) -> None:
        pids_file = tmp_path / f"pids_{tag}.json"
        child_script = (
            "import json, os, pathlib, subprocess, sys, time\n"
            "gc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            f"pathlib.Path({str(pids_file)!r}).write_text("
            "json.dumps({'child': os.getpid(), 'gc': gc.pid}), encoding='utf-8')\n"
            "time.sleep(30)\n"
        )
        holder: list[subprocess.Popen[Any] | None] = [None]
        seen_pids: dict[str, int] = {}

        def _interrupt_probe(_proc: subprocess.Popen[bytes]) -> int:
            if pids_file.is_file():
                seen_pids.update(json.loads(pids_file.read_text(encoding="utf-8")))
                raise KeyboardInterrupt("simulated Ctrl-C")
            return 0

        cmd = [sys.executable, "-c", child_script]
        with pytest.raises(KeyboardInterrupt):
            if use_spawn_managed:
                rer._spawn_managed_process(
                    cmd,
                    root=tmp_path,
                    env=dict(os.environ),
                    timeout=30,
                    prompt="",
                    startup_idle_timeout=10.0,
                    liveness_probe=_interrupt_probe,
                    active_proc_holder=holder,
                )
            else:
                rer.execute(
                    cmd,
                    tmp_path,
                    30,
                    prompt="",
                    startup_idle_timeout=10.0,
                    liveness_probe=_interrupt_probe,
                    active_proc_holder=holder,
                )

        assert holder[0] is None
        assert "child" in seen_pids and "gc" in seen_pids
        child_pid = int(seen_pids["child"])
        gc_pid = int(seen_pids["gc"])
        assert not rer._pgid_is_alive(child_pid), f"child PGID {child_pid} leaked"
        with pytest.raises(ProcessLookupError):
            os.kill(gc_pid, 0)

    _run_interrupt_case(False, "execute")
    _run_interrupt_case(True, "spawn_managed")

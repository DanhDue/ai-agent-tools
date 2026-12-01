"""Tier C1 end-to-end acceptance tests for Task 05: Bridge-safe scanners, skill docs, verify.sh §29, and full chain."""

from __future__ import annotations

from collections.abc import Iterator
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
CHECK_TASKS_SCRIPTS = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"
DOC_QC_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
BOOTSTRAP_SCRIPT = DEV_IMPL_SCRIPTS / "bootstrap_worktree.sh"
POOL_SCRIPT = DEV_IMPL_SCRIPTS / "manage_worker_pool.py"
RUN_TASK_CHECKS_SCRIPT = DEV_IMPL_SCRIPTS / "run_task_checks.py"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
CHECK_TASKS_SCRIPT = CHECK_TASKS_SCRIPTS / "check_tasks.py"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"

_ISOLATION_ENV_KEYS: tuple[str, ...] = (
    "UV_PROJECT_ENVIRONMENT",
    "VIRTUAL_ENV",
    "UV_NO_SYNC",
    "PYTHONPATH",
    "D3NEXUS_EDITABLE_REMAP",
    "D3NEXUS_PYISO_PYTHONPATH",
    "D3NEXUS_PYISO_PATH",
    "D3NEXUS_PYISO_VENV",
)

_SUITE_ROW_RE = re.compile(
    r'\(\s*"(?P<sec>[^"]+)"\s*,\s*"(?P<mode>[^"]+)"\s*,\s*"(?P<path>[^"]+)"'
    r"\s*,\s*(?P<prio>\d+)\s*,\s*(?P<doc>True|False)\s*\)"
)


@pytest.fixture(autouse=True)
def _clean_isolation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep host Python isolation env vars out of acceptance test subprocesses."""
    for key in _ISOLATION_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def short_tmp(tmp_path: Path) -> Iterator[Path]:
    """Use tmp_path when short enough for 127-byte shebang limits, else an isolated /tmp dir."""
    if len(str(tmp_path.resolve())) <= 55:
        yield tmp_path
    else:
        with tempfile.TemporaryDirectory(prefix="aw5_", dir="/tmp") as td:
            yield Path(td)


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in _ISOLATION_ENV_KEYS
        and not k.startswith("GIT_")
        and k
        not in (
            "AGY_PROFILE",
            "ANTIGRAVITY_PROFILE",
            "D3NEXUS_DISK_MIN_GB",
            "D3NEXUS_DISK_WARN_GB",
        )
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_AUTHOR_NAME"] = "AWSO Test"
    env["GIT_AUTHOR_EMAIL"] = "awso@example.invalid"
    env["GIT_COMMITTER_NAME"] = "AWSO Test"
    env["GIT_COMMITTER_EMAIL"] = "awso@example.invalid"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed in {repo}: {proc.stderr or proc.stdout}"
    )
    return proc


def _init_repo(repo: Path, *, gitignore: str = "") -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "AWSO Test")
    _git(repo, "config", "user.email", "awso@example.invalid")
    if gitignore:
        (repo / ".gitignore").write_text(gitignore, encoding="utf-8")
    (repo / "README.md").write_text("# AWSO Acceptance Fixture\n", encoding="utf-8")
    return repo


def _commit_all(repo: Path, message: str = "init") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _add_worktree(repo: Path, wt_path: Path, branch: str, base: str = "HEAD") -> Path:
    wt_path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt_path), base)
    return wt_path


def _write(base: Path, rel: str, content: str | bytes) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")
    return target


def _make_fake_bin(bin_dir: Path, name: str, *, check_exit: int = 0) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / name
    script = (
        f"#!{sys.executable}\n"
        "import sys\n"
        f"if '--check' in sys.argv[1:]:\n"
        f"    sys.exit({check_exit})\n"
        "sys.exit(0)\n"
    )
    exe.write_text(script, encoding="utf-8")
    exe.chmod(0o755)
    return exe


class TestAwsoEndToEndAcceptance_Integration:
    """Tier C1 end-to-end acceptance scenarios for Task 05."""

    def test_awso_hp_10_seeded_worktree_isolated_slot_and_gc_report(
        self,
        short_tmp: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[AWSO-HP-10] End to end, a seeded epic worktree, an import-isolated pool slot, and the gc report work together."""
        repo = _init_repo(
            short_tmp / "r",
            gitignore=".venv/\ntarget/\n.worktrees/\n.devtool/state/\n",
        )
        _write(
            repo,
            "pyproject.toml",
            '[project]\nname = "demo"\nversion = "0.1.0"\n',
        )
        _write(repo, "uv.lock", "version = 1\n")
        _write(repo, "src/demo/__init__.py", 'MARKER = "demo"\n')
        _write(repo, "src/legacy_mod.py", "LEGACY = True\n")
        _commit_all(repo, "initial repo")

        venv_dir = repo / ".venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(venv_dir)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        site_packages = next((venv_dir / "lib").glob("python*/site-packages"))
        repo_resolved = repo.resolve()
        (site_packages / "_editable_impl_demo.pth").write_text(
            f"{repo_resolved}/src\n", encoding="utf-8"
        )
        _write(repo, "target/debug/app.bin", b"\x7fELFdemo-bin")

        fake_bin = short_tmp / "bin"
        _make_fake_bin(fake_bin, "uv", check_exit=0)
        _make_fake_bin(fake_bin, "cargo", check_exit=0)

        home_dir = short_tmp / "home"
        home_dir.mkdir(parents=True, exist_ok=True)
        demo_wt = _add_worktree(repo, repo / ".worktrees" / "demo", "epic/demo")

        sub_env = _clean_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(repo),
                "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
                "D3NEXUS_DISK_MIN_GB": "0",
                "D3NEXUS_DISK_WARN_GB": "0",
            }
        )

        boot_proc = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(demo_wt)],
            cwd=str(repo),
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert boot_proc.returncode == 0, (
            f"bootstrap_worktree.sh failed ({boot_proc.returncode}):\n"
            f"STDOUT:\n{boot_proc.stdout}\nSTDERR:\n{boot_proc.stderr}"
        )

        pool_proc = subprocess.run(
            [sys.executable, str(POOL_SCRIPT), "init", "demo", "--pool-size", "1"],
            cwd=str(repo),
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert pool_proc.returncode == 0, (
            f"manage_worker_pool.py init failed ({pool_proc.returncode}):\n"
            f"STDOUT:\n{pool_proc.stdout}\nSTDERR:\n{pool_proc.stderr}"
        )

        slot = repo / ".worktrees" / "demo-slot-1"
        slot_legacy = slot / "src" / "legacy_mod.py"
        assert slot_legacy.is_file()
        slot_legacy.unlink()
        assert (demo_wt / "src" / "legacy_mod.py").is_file()

        # Verify seeded epic .venv, relinked .pth, CoW-cloned slot .venv, and non-symlink slot target.
        demo_venv = demo_wt / ".venv"
        assert demo_venv.is_dir() and not demo_venv.is_symlink()
        demo_pth = (
            next((demo_venv / "lib").glob("python*/site-packages"))
            / "_editable_impl_demo.pth"
        )
        assert demo_pth.is_file()
        expected_demo_src = f"{repo_resolved}/.worktrees/demo/src"
        assert expected_demo_src in demo_pth.read_text(encoding="utf-8").splitlines()

        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import _worktree_storage as ws_engine

        slot_venv = slot / ".venv"
        assert not slot_venv.is_symlink()
        assert slot_venv.is_dir() == ws_engine.venv_path_relocatable(slot)
        if slot_venv.is_dir():
            slot_pth = (
                next((slot_venv / "lib").glob("python*/site-packages"))
                / "_editable_impl_demo.pth"
            )
            slot_lines = slot_pth.read_text(encoding="utf-8").splitlines()
            assert f"{slot.resolve()}/src" in slot_lines
            assert expected_demo_src not in slot_lines

        slot_target = slot / "target"
        assert slot_target.is_dir() and not slot_target.is_symlink()
        assert (slot_target / "debug" / "app.bin").is_file()

        # Exercise real run_task_checks.run_command inside the slot with isolated env.
        monkeypatch.setenv("D3NEXUS_DISK_MIN_GB", "0")
        monkeypatch.setenv("D3NEXUS_DISK_WARN_GB", "0")
        monkeypatch.setenv(
            "PATH", f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}"
        )
        if str(DEV_IMPL_SCRIPTS) not in sys.path:
            sys.path.insert(0, str(DEV_IMPL_SCRIPTS))
        rtc = _load_module("run_task_checks", RUN_TASK_CHECKS_SCRIPT)

        code_demo, out_demo = rtc.run_command(
            "python -c 'import demo; print(demo.__file__)'",
            slot,
            30,
        )
        assert code_demo == 0, out_demo.decode("utf-8", "replace")
        expected_demo_file = str((slot / "src" / "demo" / "__init__.py").resolve())
        assert out_demo.decode("utf-8").strip() == expected_demo_file

        code_legacy, out_legacy = rtc.run_command(
            "python -c 'import legacy_mod'",
            slot,
            30,
        )
        legacy_text = out_legacy.decode("utf-8", "replace")
        assert code_legacy == 1, f"expected exit 1, got {code_legacy}:\n{legacy_text}"
        assert "ModuleNotFoundError" in legacy_text
        assert (demo_wt / "src" / "legacy_mod.py").is_file()
        assert (repo / ".worktrees" / ".metadata_never_index").is_file()

        gc_proc = subprocess.run(
            [
                sys.executable,
                str(D3NEXUS_BIN),
                "worktree-gc",
                "--repo-root",
                str(repo),
                "--json",
            ],
            cwd=str(repo),
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert gc_proc.returncode == 0, gc_proc.stderr
        gc_payload: dict[str, Any] = json.loads(gc_proc.stdout)
        entries_by_name = {
            entry["name"]: entry for entry in gc_payload["repos"][0]["entries"]
        }
        for name in ("demo", "demo-slot-1"):
            assert name in entries_by_name, (
                f"missing {name} in gc entries: {entries_by_name}"
            )
            assert entries_by_name[name]["bucket"] == "DIRTY_PROTECTED"
            assert entries_by_name[name]["reason"] == "live_heartbeat"

    def test_awso_ar_05_skill_docs_and_verify_section_29(self) -> None:
        """[AWSO-AR-05] Skill docs describe the new mount split, automatic isolation, and worktree-gc, and verify.sh registers every AWSO suite."""
        skill_paths = (
            REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md",
            REPO_ROOT / "skills" / "using-git-worktrees" / "SKILL.md",
            REPO_ROOT / "skills" / "subagent-driven-development" / "SKILL.md",
            REPO_ROOT / "skills" / "python-quality-check" / "SKILL.md",
        )
        doc_proc = subprocess.run(
            [sys.executable, str(DOC_QC_SCRIPT), *(str(p) for p in skill_paths)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert doc_proc.returncode == 0, (
            f"check_document.py failed:\n{doc_proc.stdout}\n{doc_proc.stderr}"
        )

        dev_impl = skill_paths[0].read_text(encoding="utf-8")
        worktrees = skill_paths[1].read_text(encoding="utf-8")
        sdd = (skill_paths[2].parent / "references" / "setup.md").read_text(
            encoding="utf-8"
        )
        py_qc = skill_paths[3].read_text(encoding="utf-8")

        pinned_literal = 'UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"'
        for rel_name, text in (
            ("skills/dev-implementation/SKILL.md", dev_impl),
            ("skills/using-git-worktrees/SKILL.md", worktrees),
            ("skills/subagent-driven-development/references/setup.md", sdd),
        ):
            assert pinned_literal in text, f"{rel_name} missing {pinned_literal!r}"
            assert "build_isolated_python_env" in text, (
                f"{rel_name} missing 'build_isolated_python_env'"
            )
            assert "_worktree_storage.py exec" in text, (
                f"{rel_name} missing '_worktree_storage.py exec'"
            )

        assert "d3nexus worktree-gc" in dev_impl
        assert "d3nexus worktree-gc" in worktrees
        assert "BRIDGE_SYMLINK_PROTECTED" in worktrees
        assert "symlinks for `target`" not in dev_impl
        assert len(dev_impl.split()) <= 4500, (
            f"skills/dev-implementation/SKILL.md exceeds 4500 words: {len(dev_impl.split())}"
        )
        assert "build_isolated_python_env" in py_qc
        assert "d3nexus:python-quality-check" in py_qc

        verify_text = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")
        sec29_suites = [
            m.group("path")
            for m in _SUITE_ROW_RE.finditer(verify_text)
            if m.group("sec") == "29"
        ]
        assert sec29_suites == [
            "tests/test_awso_storage_engine.py",
            "tests/test_awso_pool_mounts_and_bootstrap.py",
            "tests/test_awso_subprocess_env_isolation.py",
            "tests/test_awso_worktree_gc_and_disk_guard.py",
            "tests/test_awso_end_to_end_acceptance.py",
        ]

    def test_awso_ar_07_bridge_symlinks_never_scanned_as_worktrees(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """[AWSO-AR-07] resume_context and check_tasks never treat a .worktrees bridge symlink as a worktree, and low_disk_space is an accepted checkpoint."""
        ws = tmp_path / "ws"
        ws.mkdir(parents=True, exist_ok=True)

        # Sibling hub repository "D3Nexus" with an in-progress task and modified tracked epic file.
        hub = _init_repo(ws / "D3Nexus")
        _write(
            hub,
            ".devtool/features/task_01_x.md",
            '---\nid: "task_01_x"\nstatus: "in-progress"\nepic: "hub_epic"\n---\n# Task 01 X\n',
        )
        _write(hub, ".devtool/epic/hub_epic/hub_epic.md", "# Hub Epic\n")
        _commit_all(hub, "hub initial")
        _write(
            hub, ".devtool/epic/hub_epic/hub_epic.md", "# Hub Epic\n\nModified line.\n"
        )

        # Satellite repository "nexus" with bridge symlink .worktrees/D3Nexus -> ../../D3Nexus
        # and a real registered worktree .worktrees/feature_a holding task_02_y.md.
        nexus = _init_repo(
            nexus_path := ws / "nexus", gitignore=".worktrees/\n.devtool/state/\n"
        )
        _write(nexus, ".devtool/features/.gitkeep", "")
        _commit_all(nexus, "nexus initial")

        feature_wt = _add_worktree(
            nexus, nexus / ".worktrees" / "feature_a", "feature_a"
        )
        _write(
            feature_wt,
            ".devtool/features/task_02_y.md",
            '---\nid: "task_02_y"\nstatus: "todo"\nepic: "feature_a"\n---\n# Task 02 Y\n',
        )
        _commit_all(feature_wt, "add feature_a task")

        bridge_link = nexus / ".worktrees" / "D3Nexus"
        os.symlink("../../D3Nexus", bridge_link)
        assert bridge_link.is_symlink()

        # Bridge-only repository to verify resolve_active_epic fallback also skips .worktrees symlinks.
        bridge_only = _init_repo(
            ws / "bridge_only", gitignore=".worktrees/\n.devtool/state/\n"
        )
        _commit_all(bridge_only, "bridge_only initial")
        (bridge_only / ".worktrees").mkdir(parents=True, exist_ok=True)
        os.symlink("../../D3Nexus", bridge_only / ".worktrees" / "D3Nexus")

        # Load modules and patch only workspace-root resolution where exposed.
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        if str(CHECK_TASKS_SCRIPTS) not in sys.path:
            sys.path.insert(0, str(CHECK_TASKS_SCRIPTS))
        resume_context = _load_module("resume_context", RESUME_SCRIPT)
        check_tasks = _load_module("check_tasks", CHECK_TASKS_SCRIPT)

        monkeypatch.setattr(resume_context, "WORKSPACE_ROOT", ws)
        capsys.readouterr()
        resume_context.scan_active_tasks(ws)
        scan_output = capsys.readouterr().out

        assert "[nexus worktree:feature_a]" in scan_output
        assert "[nexus worktree:D3Nexus]" not in scan_output
        nexus_lines = [line for line in scan_output.splitlines() if "[nexus" in line]
        assert nexus_lines
        assert all(
            "task_01_x" not in line and "D3Nexus" not in line for line in nexus_lines
        )

        collected_feature = check_tasks._collect_matching_worktrees_with_branches(
            nexus_path, "feature_a"
        )
        collected_hub = check_tasks._collect_matching_worktrees_with_branches(
            nexus_path, "D3Nexus"
        )
        collected_all = check_tasks._collect_matching_worktrees_with_branches(
            nexus_path, None
        )

        assert any(p.resolve() == feature_wt.resolve() for p, _ in collected_feature)
        assert collected_hub == []
        for candidate_path, _ in (*collected_feature, *collected_hub, *collected_all):
            assert candidate_path != bridge_link
            assert bridge_link not in candidate_path.parents
            assert candidate_path.resolve() != hub.resolve()

        active_epic = check_tasks.resolve_active_epic(nexus_path)
        assert active_epic != "hub_epic"
        assert active_epic == "feature_a"
        assert check_tasks.resolve_active_epic(bridge_only) is None

        home_dir = tmp_path / "isolated_home"
        home_dir.mkdir(parents=True, exist_ok=True)
        cp_env = _clean_env(
            {
                "HOME": str(home_dir),
                "REAL_HOME": str(home_dir),
                "WORKSPACE_ROOT": str(ws),
                "USER": "testuser",
            }
        )
        cp_proc = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "--checkpoint",
                "low_disk_space",
                "--epic",
                "demo",
                "--next",
                "free disk",
            ],
            cwd=str(nexus_path),
            env=cp_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert cp_proc.returncode == 0, (
            f"resume_context.py --checkpoint low_disk_space failed ({cp_proc.returncode}):\n"
            f"{cp_proc.stderr}"
        )
        hb_path = nexus_path / ".devtool" / "state" / "demo.heartbeat.json"
        assert hb_path.is_file()
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
        assert hb["checkpoint"]["event"] == "low_disk_space"
        assert hb["checkpoint"]["next_step"] == "free disk"


def test_awso_ar_07_bridge_symlinks_never_scanned_as_worktrees(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[AWSO-AR-07] Module-level alias matching V1 RED node ID."""
    TestAwsoEndToEndAcceptance_Integration().test_awso_ar_07_bridge_symlinks_never_scanned_as_worktrees(
        tmp_path, monkeypatch, capsys
    )


@pytest.mark.parametrize(
    "scanner_name",
    ["_has_epic_active_tasks", "extract_task_progress"],
)
def test_awso_ar_07_remaining_worktree_scans_ignore_bridge_symlinks(
    tmp_path: Path,
    scanner_name: str,
) -> None:
    """[AWSO-AR-07] Remaining check_tasks .worktrees scans skip bridge symlinks before touching target tasks."""
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)

    sibling = _init_repo(ws / "D3Nexus")
    _write(
        sibling,
        ".devtool/features/task_01_bridge.md",
        '---\nid: "task_01_bridge"\nstatus: "in-progress"\nepic: "D3Nexus"\n---\n# Bridge Active Task\n',
    )
    _write(
        sibling,
        ".devtool/epic/D3Nexus/task_02_bridge.md",
        '---\nid: "task_02_bridge"\nstatus: "review"\nepic: "D3Nexus"\n---\n# Bridge Review Task\n',
    )
    _commit_all(sibling, "sibling initial")

    repo = _init_repo(ws / "nexus", gitignore=".worktrees/\n.devtool/state/\n")
    _write(repo, ".devtool/features/.gitkeep", "")
    _commit_all(repo, "repo initial")

    bridge_link = repo / ".worktrees" / "D3Nexus"
    bridge_link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink("../../D3Nexus", bridge_link)
    assert bridge_link.is_symlink()

    if str(CHECK_TASKS_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(CHECK_TASKS_SCRIPTS))
    check_tasks = _load_module("check_tasks", CHECK_TASKS_SCRIPT)

    if scanner_name == "_has_epic_active_tasks":
        assert check_tasks._has_epic_active_tasks(repo, "D3Nexus") is False
    elif scanner_name == "extract_task_progress":
        progress = check_tasks.extract_task_progress(repo, "D3Nexus")
        assert progress.total_tasks == 0
        assert progress.tasks == []
    else:
        pytest.fail(f"Unexpected scanner_name: {scanner_name}")

"""A plugin install holds the committed files only, never what lies around in the checkout."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json")

# Copies its argument like kiro-cli 3.14.0: every file, and each link as an absolute link to the source.
KIRO_STUB = """#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
assert sys.argv[1:3] == ["powers", "install"], sys.argv
if os.environ.get("KIRO_FAILS"):
    sys.exit("stub: cannot install")
source = pathlib.Path(sys.argv[3])
if not source.is_dir():
    sys.exit("No power named that in the catalog, and no directory at that path")
name = json.loads((source / "plugin.json").read_text())["name"]
home = pathlib.Path(os.environ["HOME"])
with (pathlib.Path(__file__).parents[1] / "installs.log").open("a") as log:
    log.write(f"{(home / '.kiro').resolve()}\\n")
target = home / ".kiro/powers/installed" / name
shutil.rmtree(target, ignore_errors=True)
shutil.copytree(source, target, symlinks=True)
for link in [p for p in target.rglob("*") if p.is_symlink()]:
    real = (source / link.relative_to(target)).resolve()
    link.unlink()
    link.symlink_to(real)
"""

# Copies the marketplace folder into the cache like Claude Code does for a marketplace on disk.
CLAUDE_STUB = """#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
if sys.argv[1:3] == ["plugin", "update"]:
    version = json.loads(pathlib.Path("plugin.json").read_text())["version"]
    cache = pathlib.Path(os.environ["HOME"]) / ".claude/plugins/cache/danhdue-agent-tools/d3nexus" / version
    shutil.copytree(".", cache, symlinks=True, ignore=shutil.ignore_patterns(".git"))
"""


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("GIT_", "CLAUDE_")) and k != "KIRO_FAILS"
    }
    env.update(
        PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        HOME=str(tmp_path / "home"),
        REAL_HOME=str(tmp_path / "home"),
        TMPDIR=str(tmp_path / "tmp"),
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Test User",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test User",
        GIT_COMMITTER_EMAIL="test@example.com",
    )
    return env | extra


def _run(tmp_path: Path, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=tmp_path / "kit",
        env=_env(tmp_path, **extra),
        capture_output=True,
        text=True,
        check=False,
    )


def _files(folder: Path) -> set[str]:
    return {
        str(p.relative_to(folder))
        for p in folder.rglob("*")
        if p.is_file() or p.is_symlink()
    }


@pytest.fixture
def kit(tmp_path: Path) -> Path:
    """A small kit at 1.0.0 with a remote, ignored leftovers, an untracked file and an open edit."""
    for name in ("bin", "tmp", "home/.kiro", "home/.claude"):
        (tmp_path / name).mkdir(parents=True)
    for name, text in {
        "kiro-cli": KIRO_STUB,
        "claude": CLAUDE_STUB,
        "codex": "#!/bin/sh\n",
    }.items():
        (tmp_path / "bin" / name).write_text(text, encoding="utf-8")
        (tmp_path / "bin" / name).chmod(0o755)

    repo = tmp_path / "kit"
    for rel in MANIFESTS:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(json.dumps({"name": "d3nexus", "version": "1.0.0"}))
    (repo / ".claude-plugin/marketplace.json").write_text(
        json.dumps({"plugins": [{"name": "d3nexus", "version": "1.0.0"}]})
    )
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 1.1.0 — 2026-12-26\n\nNew.\n")
    (repo / "RELEASE_NOTES.md").write_text("notes\n")
    (repo / "CLAUDE.md").write_text("rules\n")
    (repo / "AGENTS.md").symlink_to("CLAUDE.md")
    (repo / ".gitignore").write_text(".worktrees/\nbuild/\n__pycache__/\n*.log\n")
    (repo / "skills/a b").mkdir(parents=True)
    (repo / "skills/a b/SKILL.md").write_text("committed\n")
    (repo / "scripts").mkdir()
    (repo / "scripts/verify.sh").write_text("#!/bin/sh\n")
    for name in ("release.sh", "install_kiro_power.sh"):
        if (REPO_ROOT / "scripts" / name).is_file():
            shutil.copy2(REPO_ROOT / "scripts" / name, repo / "scripts" / name)

    subprocess.run(
        ["git", "init", "-q", "--bare", str(tmp_path / "origin")], check=True
    )
    for args in (
        ("init", "-q", "-b", "main"),
        ("remote", "add", "origin", str(tmp_path / "origin")),
        ("add", "-A"),
        ("commit", "-q", "-m", "Base"),
    ):
        done = _run(tmp_path, "git", *args)
        assert done.returncode == 0, done.stderr

    for rel in (
        ".worktrees/other/unmerged.py",
        "build/run.txt",
        "skills/a b/__pycache__/x.pyc",
        "skills/a b/note.log",
    ):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("leftover\n")
    return repo


def _tracked(tmp_path: Path) -> set[str]:
    return set(_run(tmp_path, "git", "ls-files", "-z").stdout.strip("\0").split("\0"))


def _power(tmp_path: Path) -> Path:
    return tmp_path / "home/.kiro/powers/installed/d3nexus"


def test_the_kiro_power_holds_exactly_the_committed_files(
    tmp_path: Path, kit: Path
) -> None:
    (kit / "skills/a b/SKILL.md").write_text("open edit\n")
    (kit / "untracked.py").write_text("new\n")

    done = _run(tmp_path, "scripts/install_kiro_power.sh")

    assert done.returncode == 0, done.stderr
    assert _files(_power(tmp_path)) == _tracked(tmp_path)
    assert (_power(tmp_path) / "skills/a b/SKILL.md").read_text() == "committed\n"
    # The folder it was installed from is gone, so a link into it would lead nowhere.
    assert not (_power(tmp_path) / "AGENTS.md").is_symlink()
    assert (_power(tmp_path) / "AGENTS.md").read_text() == "rules\n"
    assert list((tmp_path / "tmp").iterdir()) == []


def test_the_kiro_power_can_be_installed_from_a_tag(tmp_path: Path, kit: Path) -> None:
    _run(tmp_path, "git", "tag", "v1.0.0")
    (kit / "skills/a b/SKILL.md").write_text("later\n")
    _run(tmp_path, "git", "commit", "-qam", "Later")

    done = _run(tmp_path, "scripts/install_kiro_power.sh", "v1.0.0")

    assert done.returncode == 0, done.stderr
    assert (_power(tmp_path) / "skills/a b/SKILL.md").read_text() == "committed\n"


@pytest.mark.parametrize(
    ("args", "extra"), [((), {"KIRO_FAILS": "1"}), (("no-such-ref",), {})]
)
def test_a_failed_kiro_install_is_reported_and_leaves_nothing_behind(
    tmp_path: Path, kit: Path, args: tuple[str, ...], extra: dict[str, str]
) -> None:
    done = _run(tmp_path, "scripts/install_kiro_power.sh", *args, **extra)

    assert done.returncode != 0
    assert done.stderr.strip()
    assert not _power(tmp_path).exists()
    assert list((tmp_path / "tmp").iterdir()) == []


def test_a_release_installs_the_committed_files_only(tmp_path: Path, kit: Path) -> None:
    done = _run(tmp_path, "bash", "scripts/release.sh", "1.1.0")

    assert done.returncode == 0, done.stdout + done.stderr
    cache = tmp_path / "home/.claude/plugins/cache/danhdue-agent-tools/d3nexus/1.1.0"
    for installed in (_power(tmp_path), cache):
        assert _files(installed) == _tracked(tmp_path), installed
        version = json.loads((installed / "plugin.json").read_text())["version"]
        assert version == "1.1.0"
    # The checkout itself keeps its leftovers.
    assert (kit / ".worktrees/other/unmerged.py").is_file()
    assert (kit / "skills/a b/note.log").is_file()


def test_a_release_installs_the_power_once_for_every_profile_that_uses_kiro(
    tmp_path: Path, kit: Path
) -> None:
    homes = tmp_path / "home/antigravity_homes"
    # The launcher of the profiles makes `.gemini` in each of them.
    for name in ("old power", "no power yet", "linked", "no kiro"):
        (homes / name / ".gemini").mkdir(parents=True)
    old = homes / "old power/.kiro/powers/installed/d3nexus"
    old.mkdir(parents=True)
    (old / "plugin.json").write_text(json.dumps({"version": "1.0.0"}))
    new = homes / "no power yet/.kiro/powers/installed/d3nexus"
    (homes / "no power yet/.kiro").mkdir()
    (homes / "linked/.kiro").symlink_to(tmp_path / "home/.kiro")
    # A folder of projects beside the profiles; `.kiro` holds the settings of a workspace here.
    (homes / "AllProjects/.kiro").mkdir(parents=True)

    # The release runs in a profile that shares the Kiro folder of the real home.
    done = _run(
        tmp_path, "bash", "scripts/release.sh", "1.1.0", HOME=str(homes / "linked")
    )

    assert done.returncode == 0, done.stdout + done.stderr
    for power in (_power(tmp_path), old, new):
        assert _files(power) == _tracked(tmp_path), power
    assert not (homes / "no kiro/.kiro").exists(), "a profile without Kiro gets nothing"
    assert not list((homes / "AllProjects/.kiro").iterdir()), "not a profile"
    installs = (tmp_path / "installs.log").read_text().splitlines()
    assert sorted(installs) == sorted(
        str(power.parents[2]) for power in (_power(tmp_path), old, new)
    )


def test_a_release_says_when_kiro_was_not_updated(tmp_path: Path, kit: Path) -> None:
    done = _run(tmp_path, "bash", "scripts/release.sh", "1.1.0", KIRO_FAILS="1")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "stub: cannot install" in done.stdout + done.stderr
    assert "Kiro power was not updated" in done.stdout + done.stderr


def test_no_document_names_a_kiro_command_that_fails_or_copies_leftovers() -> None:
    """kiro-cli takes a catalog name or a folder, and copies a checkout with all its leftovers."""
    for rel in ("README.md", "RELEASE_NOTES.md", "scripts/release.sh"):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "powers install http" not in text, rel
        assert "powers install ." not in text, rel
        assert "powers install <path-or-url>" not in text, rel

"""Tests for seeding gitignored Dart codegen outputs and bootstrap REPO_ROOT resolution."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
BOOTSTRAP = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "bootstrap_worktree.sh"
)
OLD_NS = 1_000_000_000 * 1_000_000_000


def _load_storage() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_rwc_codegen_storage", STORAGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_rwc_codegen_storage"] = module
    spec.loader.exec_module(module)
    return module


ws = _load_storage()

GENERATED = (
    "lib/app.g.dart",
    "lib/generated/strings.dart",
    "packages/core/lib/model.freezed.dart",
    "packages/core/lib/di.config.dart",
    "packages/core/test/model_test.mocks.dart",
    "lib/gen/assets.gen.dart",
)


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_AUTHOR_NAME="RWC Test",
        GIT_AUTHOR_EMAIL="rwc@example.invalid",
        GIT_COMMITTER_NAME="RWC Test",
        GIT_COMMITTER_EMAIL="rwc@example.invalid",
    )
    return env


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_repo(root: Path) -> Path:
    repo = root / "repo"
    _write(repo / "pubspec.yaml", "name: app\nworkspace:\n  - packages/core\n")
    _write(repo / "pubspec.lock", "packages: {}\n")
    _write(
        repo / ".gitignore",
        "*.g.dart\n*.freezed.dart\n*.config.dart\n*.mocks.dart\n*.gen.dart\n"
        "**/generated/\nbuild/\n.dart_tool/\n",
    )
    _write(repo / "lib" / "app.dart", "part 'app.g.dart';\n")
    _write(
        repo / "packages" / "core" / "pubspec.yaml",
        "name: core\nresolution: workspace\n",
    )
    _write(
        repo / "packages" / "core" / "lib" / "model.dart",
        "part 'model.freezed.dart';\n",
    )
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    for rel in GENERATED:
        _write(repo / rel, f"// generated {rel}\n")
        os.utime(repo / rel, ns=(OLD_NS, OLD_NS))
    _write(repo / "build" / "out.g.dart", "// build output\n")
    _write(repo / ".dart_tool" / "x.g.dart", "// tool cache\n")
    return repo


def _add_worktree(repo: Path, root: Path) -> Path:
    wt = root / "wt"
    _git(repo, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    return wt


class TestSeedCodegenOutputs:
    def test_fresh_worktree_gets_every_codegen_file(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.status == "seeded"
        assert result.seeded == len(GENERATED)
        assert result.stale_packages == ()
        for rel in GENERATED:
            assert (wt / rel).read_text(encoding="utf-8") == f"// generated {rel}\n"
            assert os.lstat(wt / rel).st_mtime_ns == OLD_NS
        assert not (wt / "build" / "out.g.dart").exists()
        assert not (wt / ".dart_tool" / "x.g.dart").exists()

    def test_dirty_source_in_worktree_skips_only_that_package(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(wt / "packages" / "core" / "lib" / "model.dart", "// edited\n")

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.stale_packages == ("packages/core",)
        assert (wt / "lib" / "app.g.dart").exists()
        assert (wt / "lib" / "generated" / "strings.dart").exists()
        assert not (wt / "packages" / "core" / "lib" / "model.freezed.dart").exists()
        assert not (
            wt / "packages" / "core" / "test" / "model_test.mocks.dart"
        ).exists()

    def test_committed_change_after_base_head_marks_package_stale(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(wt / "lib" / "app.dart", "part 'app.g.dart';\n// changed\n")
        _git(wt, "commit", "-q", "-am", "branch change")

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.stale_packages == ("",)
        assert not (wt / "lib" / "app.g.dart").exists()
        assert (wt / "packages" / "core" / "lib" / "model.freezed.dart").exists()

    def test_untracked_new_source_in_base_marks_package_stale(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(repo / "packages" / "core" / "lib" / "extra.dart", "class Extra {}\n")

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.stale_packages == ("packages/core",)

    def test_non_input_changes_do_not_block_seeding(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(repo / "notes" / "observation.md", "# note\n")
        _write(repo / "README.md", "# dirty readme\n")

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.stale_packages == ()
        assert result.seeded == len(GENERATED)

    def test_lockfile_change_marks_every_package_stale(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(wt / "pubspec.lock", "packages: {changed: true}\n")

        result = ws.seed_codegen_outputs(repo, wt)

        assert result.stale_packages == ("", "packages/core")
        assert result.seeded == 0

    def test_existing_files_are_not_overwritten(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        wt = _add_worktree(repo, tmp_path)
        _write(wt / "lib" / "app.g.dart", "// already regenerated\n")

        result = ws.seed_codegen_outputs(repo, wt)

        assert (wt / "lib" / "app.g.dart").read_text(
            encoding="utf-8"
        ) == "// already regenerated\n"
        assert result.seeded == len(GENERATED) - 1

    def test_non_dart_repo_is_skipped(self, tmp_path: Path) -> None:
        plain = tmp_path / "plain"
        plain.mkdir()

        assert ws.seed_codegen_outputs(plain, plain).status == "not_dart"


def test_bootstrap_seed_cli_reports_codegen(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    wt = _add_worktree(repo, tmp_path)
    env = _git_env()
    env.update(D3NEXUS_WARM_BASE="0", D3NEXUS_CACHE_ROOT=str(tmp_path / "cache"))

    proc = subprocess.run(
        [
            sys.executable,
            str(STORAGE_PATH),
            "bootstrap-seed",
            "--repo-root",
            str(repo),
            "--worktree",
            str(wt),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "CODEGEN_SEED_STATUS=seeded" in lines
    assert f"CODEGEN_SEEDED_FILES={len(GENERATED)}" in lines
    assert (wt / "lib" / "generated" / "strings.dart").exists()


def test_bootstrap_resolves_repo_root_from_worktree_not_cwd(tmp_path: Path) -> None:
    """Running bootstrap from another repo's directory must not read that repo's files."""
    base = tmp_path / "base"
    _write(base / "README.md", "base\n")
    _write(base / ".gitignore", ".env\n")
    _git(base, "init", "-q", "-b", "develop")
    _git(base, "add", "-A")
    _git(base, "commit", "-q", "-m", "init")
    _write(base / ".env", "FROM=base\n")
    wt = tmp_path / "wt"
    _git(base, "worktree", "add", "-q", "--detach", str(wt), "HEAD")

    other = tmp_path / "other"
    _write(other / "README.md", "other\n")
    _write(other / ".gitignore", ".env\n")
    _git(other, "init", "-q", "-b", "main")
    _git(other, "add", "-A")
    _git(other, "commit", "-q", "-m", "init")
    _write(other / ".env", "FROM=other\n")

    env = _git_env()
    env.update(D3NEXUS_WARM_BASE="0", D3NEXUS_CACHE_ROOT=str(tmp_path / "cache"))
    subprocess.run(
        ["bash", str(BOOTSTRAP), str(wt)],
        cwd=other,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert (wt / ".env").read_text(encoding="utf-8") == "FROM=base\n"

"""Tests for warm-base --stack dart and the base codegen freshness signal in bootstrap-seed."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
SCHEMA_PATH = (
    REPO_ROOT
    / "skills"
    / "flutter-quality-check"
    / "resources"
    / "schemas"
    / "flutter-quality.schema.json"
)


def _load_storage() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_rwc_dart_storage", STORAGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["_rwc_dart_storage"] = module
    spec.loader.exec_module(module)
    return module


ws = _load_storage()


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


def _make_repo(root: Path, codegen: object = ("true",)) -> Path:
    repo = root / "repo"
    _write(repo / "pubspec.yaml", "name: app\nworkspace:\n  - packages/core\n")
    _write(repo / "pubspec.lock", "packages: {}\n")
    _write(repo / ".gitignore", "*.g.dart\n**/generated/\n.dart_tool/\n")
    _write(repo / "lib" / "app.dart", "part 'app.g.dart';\n")
    _write(repo / "packages" / "core" / "pubspec.yaml", "name: core\n")
    _write(repo / "packages" / "core" / "lib" / "model.dart", "class Model {}\n")
    _write(repo / "README.md", "# app\n")
    caps: dict[str, object] = {"analyze": ["fvm", "flutter", "analyze"]}
    if codegen is not None:
        caps["codegen"] = list(codegen) if isinstance(codegen, tuple) else codegen
    _write(
        repo / ".agents" / "quality" / "flutter-quality.json",
        json.dumps({"schema_version": 1, "capabilities": caps}),
    )
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _env(tmp_path: Path) -> dict[str, str]:
    return {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")}


def _stamp(repo: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads(
        (repo / ws.WARM_STAMP_RELS["dart"]).read_text(encoding="utf-8")
    )
    return data


class TestDartWarm:
    def test_steps_come_from_manifest_codegen_capability(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, codegen=("./scripts/genCodegen.sh",))
        calls: list[tuple[str, ...]] = []

        def runner(argv: tuple[str, ...], cwd: Path) -> int:
            calls.append(argv)
            return 0

        result = ws.warm_base(repo, stack="dart", env=_env(tmp_path), runner=runner)

        assert result.status == "warmed"
        assert calls == [("./scripts/genCodegen.sh",)]
        assert _stamp(repo)["sha"] == _git(repo, "rev-parse", "HEAD")
        assert _stamp(repo)["stack"] == "dart"
        assert not (repo / ws.WARM_STAMP_RELS["rust"]).exists()

    def test_command_object_form_is_accepted(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, codegen={"command": ["melos", "run", "gen"]})
        calls: list[tuple[str, ...]] = []

        ws.warm_base(
            repo,
            stack="dart",
            env=_env(tmp_path),
            runner=lambda a, c: calls.append(a) or 0,
        )

        assert calls == [("melos", "run", "gen")]

    def test_unrelated_dirty_file_does_not_block(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        _write(repo / "README.md", "# local notes\n")
        _write(repo / "notes" / "todo.md", "- x\n")

        result = ws.warm_base(
            repo, stack="dart", env=_env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "warmed"

    def test_dirty_codegen_input_blocks(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        _write(repo / "lib" / "app.dart", "// edited\n")

        result = ws.warm_base(
            repo, stack="dart", env=_env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "skipped_dirty"
        assert not (repo / ws.WARM_STAMP_RELS["dart"]).exists()

    def test_untracked_codegen_input_blocks(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        _write(repo / "packages" / "core" / "lib" / "extra.dart", "class Extra {}\n")

        result = ws.warm_base(
            repo, stack="dart", env=_env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "skipped_dirty"
        assert "packages/core" in result.detail

    def test_step_that_modifies_tracked_files_is_not_stamped(
        self, tmp_path: Path
    ) -> None:
        repo = _make_repo(tmp_path)

        def runner(argv: tuple[str, ...], cwd: Path) -> int:
            _write(cwd / "lib" / "app.dart", "// reformatted by codegen\n")
            return 0

        result = ws.warm_base(repo, stack="dart", env=_env(tmp_path), runner=runner)

        assert result.status == "skipped_moved"
        assert not (repo / ws.WARM_STAMP_RELS["dart"]).exists()

    def test_missing_codegen_capability_is_unsupported(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, codegen=None)

        result = ws.warm_base(
            repo, stack="dart", env=_env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "unsupported_stack"

    def test_rust_still_requires_a_fully_clean_tree(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        _write(repo / "README.md", "# dirty\n")

        result = ws.warm_base(
            repo, stack="rust", steps=(), env=_env(tmp_path), runner=lambda a, c: 0
        )

        assert result.status == "skipped_dirty"


def _seed(repo: Path, wt: Path, tmp_path: Path) -> list[str]:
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
    return proc.stdout.splitlines()


def test_bootstrap_seed_reports_base_codegen_freshness(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    wt1 = tmp_path / "wt1"
    _git(repo, "worktree", "add", "-q", "--detach", str(wt1), "HEAD")

    assert "CODEGEN_BASE_FRESH=0" in _seed(repo, wt1, tmp_path)

    ws.warm_base(repo, stack="dart", env=_env(tmp_path), runner=lambda a, c: 0)
    wt2 = tmp_path / "wt2"
    _git(repo, "worktree", "add", "-q", "--detach", str(wt2), "HEAD")

    assert "CODEGEN_BASE_FRESH=1" in _seed(repo, wt2, tmp_path)


def test_cli_runs_dart_warm(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, codegen=("true",))
    env = _git_env()
    env["D3NEXUS_CACHE_ROOT"] = str(tmp_path / "cache")

    proc = subprocess.run(
        [
            sys.executable,
            str(STORAGE_PATH),
            "warm-base",
            "--repo-root",
            str(repo),
            "--stack",
            "dart",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, proc.stderr
    assert "WARM_STATUS=warmed" in proc.stdout.splitlines()


def test_flutter_schema_accepts_codegen_capability() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    codegen = schema["properties"]["capabilities"]["properties"]["codegen"]

    assert codegen["type"] == "array"

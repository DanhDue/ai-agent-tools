"""Integration and unit tests for nested built-in proof_keep_globs (VLH Task 01)."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

import vint_support as support

registry: Any = support.load_script_module("_stack_lifecycle_registry")
proof_revert: Any = support.load_script_module("proof_revert")

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

_VLH_HP_01_BUILD_FILES: tuple[str, ...] = (
    ".cargo/config.toml",
    "Runner.xcodeproj/project.pbxproj",
    "android/gradle/libs.versions.toml",
    "crate/.cargo/config.toml",
    "gradle/libs.versions.toml",
    "ios/Runner.xcodeproj/project.pbxproj",
)


@dataclass(frozen=True)
class VlhScratchFixture:
    """Hermetic git repository and state directory rooted strictly inside tmp_path."""

    repo: Path
    state_dir: Path
    home_dir: Path
    git_env: dict[str, str]


def build_vlh_git_env(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Build a hermetic subprocess git environment rooted inside tmp_path."""
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    base_env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    git_env = {
        **base_env,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "HOME": str(home_dir),
        "REAL_HOME": str(home_dir),
        "GIT_AUTHOR_NAME": "VLH Test",
        "GIT_AUTHOR_EMAIL": "vlh@example.com",
        "GIT_COMMITTER_NAME": "VLH Test",
        "GIT_COMMITTER_EMAIL": "vlh@example.com",
    }
    return home_dir, git_env


def _run_git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _write_files(root: Path, files: Mapping[str, str]) -> None:
    for rel_path, content in files.items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def init_vlh_scratch_repo(
    tmp_path: Path,
    base_files: Mapping[str, str],
    *,
    repo_name: str = "repo",
) -> VlhScratchFixture:
    """Initialize a scratch git repo on branch main with isolated .devtool/state."""
    home_dir, git_env = build_vlh_git_env(tmp_path)
    repo = tmp_path / repo_name
    repo.mkdir(parents=True, exist_ok=True)
    state_dir = repo / ".devtool" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    _run_git(repo, git_env, "init", "-q", "-b", "main")
    _write_files(repo, {".gitignore": "build/\n.worktrees/\n", **base_files})
    _run_git(repo, git_env, "add", "-A")
    _run_git(repo, git_env, "commit", "-q", "-m", "Base commit")
    return VlhScratchFixture(
        repo=repo,
        state_dir=state_dir,
        home_dir=home_dir,
        git_env=git_env,
    )


def _commit_on_feature_branch(
    fixture: VlhScratchFixture,
    branch: str,
    message: str,
    files: Mapping[str, str],
) -> str:
    _run_git(fixture.repo, fixture.git_env, "checkout", "-q", "-b", branch)
    _write_files(fixture.repo, files)
    _run_git(fixture.repo, fixture.git_env, "add", "-A")
    _run_git(fixture.repo, fixture.git_env, "commit", "-q", "-m", message)
    return _run_git(fixture.repo, fixture.git_env, "rev-parse", "HEAD")


def _apply_hermetic_env(
    monkeypatch: pytest.MonkeyPatch, fixture: VlhScratchFixture
) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(fixture.home_dir))
    monkeypatch.setenv("REAL_HOME", str(fixture.home_dir))


def test_vlh_hp_01_nested_and_root_build_files_stay_in_kept_paths_under_builtin_proof_keep_globs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-HP-01] [Tier C - Integration] Nested and root build files stay in kept_paths under built-in proof_keep_globs."""
    base_files = {path: f"# base {path}\n" for path in _VLH_HP_01_BUILD_FILES}
    base_files["src/app.py"] = "VALUE = 1\n"
    fixture = init_vlh_scratch_repo(tmp_path, base_files)
    _apply_hermetic_env(monkeypatch, fixture)

    head_files = {path: f"# head {path}\n" for path in _VLH_HP_01_BUILD_FILES}
    head_files["src/app.py"] = "VALUE = 2\n"
    _commit_on_feature_branch(
        fixture,
        "feature/nested-build-files",
        "Feature commit updating build files and app",
        head_files,
    )

    plan = proof_revert.compute_revert_set(fixture.repo, "main")

    assert plan.revert_paths == ("src/app.py",)
    for expected_kept in _VLH_HP_01_BUILD_FILES:
        assert expected_kept in plan.kept_paths
    assert plan.kept_paths == _VLH_HP_01_BUILD_FILES


def test_vlh_ec_01_custom_manifest_slash_globs_without_double_star_remain_root_anchored() -> (
    None
):
    """[VLH-EC-01] [Tier A - Unit] Custom manifest slash-containing proof_keep_globs without **/ remain root-anchored."""
    custom_globs = ("apps/web/package.json", "**/gradle/**", "Cargo.lock")

    assert registry.is_proof_kept_path("apps/web/package.json", custom_globs) is True
    assert (
        registry.is_proof_kept_path("nested/apps/web/package.json", custom_globs)
        is False
    )
    assert (
        registry.is_proof_kept_path(
            "gradle/wrapper/gradle-wrapper.properties", custom_globs
        )
        is True
    )
    assert (
        registry.is_proof_kept_path(
            "mobile/android/gradle/wrapper/gradle-wrapper.properties", custom_globs
        )
        is True
    )
    assert registry.is_proof_kept_path("crates/core/Cargo.lock", custom_globs) is True


def test_vlh_ar_01_fixtures_stay_inside_tmp_path(tmp_path: Path) -> None:
    """[VLH-AR-01] [Tier A - Unit] Epic test fixtures and git environment stay strictly isolated inside tmp_path."""
    fixture = init_vlh_scratch_repo(tmp_path, {"README.md": "isolated\n"})
    resolved_tmp = tmp_path.resolve()

    assert fixture.repo.resolve().is_relative_to(resolved_tmp)
    assert fixture.state_dir.resolve().is_relative_to(resolved_tmp)
    assert fixture.state_dir.is_dir()
    assert fixture.git_env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert Path(fixture.git_env["HOME"]).resolve().is_relative_to(resolved_tmp)
    assert Path(fixture.git_env["REAL_HOME"]).resolve().is_relative_to(resolved_tmp)


class TestVlhProofKeepGlobsIntegration:
    """Integration coverage for built-in nested proof_keep_globs and root-anchored overrides."""

    @pytest.mark.parametrize(
        ("rel_path", "globs", "expected"),
        [
            (".cargo/config.toml", ("**/.cargo/config.toml",), True),
            ("crate/.cargo/config.toml", ("**/.cargo/config.toml",), True),
            ("services/api/.cargo/config.toml", ("**/.cargo/config.toml",), True),
            ("crate/.cargo/other.toml", ("**/.cargo/config.toml",), False),
            ("gradle/libs.versions.toml", ("**/gradle/**",), True),
            ("android/gradle/libs.versions.toml", ("**/gradle/**",), True),
            ("mobile/android/gradle/wrapper/gradle.jar", ("**/gradle/**",), True),
            ("Runner.xcodeproj/project.pbxproj", ("**/*.xcodeproj/**",), True),
            ("ios/Runner.xcodeproj/project.pbxproj", ("**/*.xcodeproj/**",), True),
            (
                "apps/mobile/ios/App.xcodeproj/xcshareddata/xcschemes/App.xcscheme",
                ("**/*.xcodeproj/**",),
                True,
            ),
            ("apps/web/package.json", ("apps/web/package.json",), True),
            ("nested/apps/web/package.json", ("apps/web/package.json",), False),
        ],
    )
    def test_nested_and_root_keep_glob_branches(
        self, rel_path: str, globs: tuple[str, ...], expected: bool
    ) -> None:
        """[VLH-EC-01] [Tier A - Unit] Built-in **/ globs match root and nested paths while bare slash globs stay root-anchored."""
        assert registry.is_proof_kept_path(rel_path, globs) is expected

    def test_apply_revert_preserves_nested_and_root_build_files_in_detached_worktree(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-HP-01] [Tier C - Integration] apply_revert keeps nested and root build files at HEAD while reverting source."""
        base_files = {path: f"# base {path}\n" for path in _VLH_HP_01_BUILD_FILES}
        base_files["src/app.py"] = "VALUE = 1\n"
        fixture = init_vlh_scratch_repo(tmp_path, base_files)
        _apply_hermetic_env(monkeypatch, fixture)

        head_files = {path: f"# head {path}\n" for path in _VLH_HP_01_BUILD_FILES}
        head_files["src/app.py"] = "VALUE = 2\n"
        _commit_on_feature_branch(
            fixture,
            "feature/apply-revert",
            "Update build files and source",
            head_files,
        )

        monkeypatch.setattr(proof_revert, "STATE_PROBES", {})
        merge_base = _run_git(fixture.repo, fixture.git_env, "rev-parse", "main")
        plan = proof_revert.compute_revert_set(fixture.repo, merge_base)

        proof_worktree = tmp_path / "proof-worktree"
        _run_git(
            fixture.repo,
            fixture.git_env,
            "worktree",
            "add",
            "-q",
            "--detach",
            str(proof_worktree),
            "HEAD",
        )
        proof_revert.apply_revert(proof_worktree, plan)

        assert (proof_worktree / "src/app.py").read_text(encoding="utf-8") == (
            "VALUE = 1\n"
        )
        for kept_path in _VLH_HP_01_BUILD_FILES:
            assert (proof_worktree / kept_path).read_text(encoding="utf-8") == (
                f"# head {kept_path}\n"
            )

    def test_custom_manifest_override_stays_root_anchored_in_compute_revert_set(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[VLH-EC-01] [Tier C - Integration] Manifest slash-glob overrides keep root match and revert nested paths."""
        web_manifest = json.dumps({"proof_keep_globs": ["apps/web/package.json"]})
        fixture = init_vlh_scratch_repo(
            tmp_path,
            {
                ".agents/quality/web-quality.json": web_manifest,
                "apps/web/package.json": '{"version": "1.0.0"}\n',
                "nested/apps/web/package.json": '{"version": "1.0.0"}\n',
                "android/gradle/libs.versions.toml": "[versions]\nkotlin = '2.0.0'\n",
            },
        )
        _apply_hermetic_env(monkeypatch, fixture)
        _commit_on_feature_branch(
            fixture,
            "feature/custom-override",
            "Modify root/nested web manifests and nested gradle catalog",
            {
                "apps/web/package.json": '{"version": "2.0.0"}\n',
                "nested/apps/web/package.json": '{"version": "2.0.0"}\n',
                "android/gradle/libs.versions.toml": "[versions]\nkotlin = '2.1.0'\n",
            },
        )

        plan = proof_revert.compute_revert_set(fixture.repo, "main")

        assert plan.revert_paths == ("nested/apps/web/package.json",)
        assert plan.kept_paths == (
            "android/gradle/libs.versions.toml",
            "apps/web/package.json",
        )

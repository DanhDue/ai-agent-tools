"""Integration tests for Task 01: standalone native Android and iOS project charter globs.

Covers BDD Scenarios:
- KFHM-HP-01: Charter init detects standalone Android Native Gradle, Konsist, BCV, and
  project-rule globs.
- KFHM-HP-02: Charter init detects standalone iOS Native Tuist, SwiftPM, ArchTests,
  Info.plist, and entitlements globs.
- KFHM-EC-01: Charter init emits zero unmatched native Android or iOS globs on Rust,
  Python, Flutter, and OSS kit repositories.
- KFHM-AR-01: Charter scaffolding and test fixtures stay strictly confined to pytest
  tmp_path live-store sentinel boundaries.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Protocol, TypeVar

if TYPE_CHECKING:
    _TestFn = TypeVar("_TestFn", bound=Callable[..., None])

    class _PytestMark(Protocol):
        def parametrize(
            self,
            argnames: str | Sequence[str],
            argvalues: Iterable[object],
        ) -> Callable[[_TestFn], _TestFn]: ...

    class _PytestModule(Protocol):
        mark: _PytestMark

    pytest: _PytestModule
else:
    import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECT_CHARTER_SCRIPT = REPO_ROOT / "scripts" / "project_charter.py"

_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)

_ANDROID_NATIVE_GLOBS: tuple[str, ...] = (
    "build.gradle*",
    "settings.gradle*",
    "gradle/libs.versions.toml",
    "buildSrc/**",
    "app/build.gradle*",
    "app/proguard-rules.pro",
    "app/src/main/AndroidManifest.xml",
    "konsist-test/**",
    "packages/*/api/**",
    "features/*/api/**",
)

_IOS_NATIVE_GLOBS: tuple[str, ...] = (
    "Project.swift",
    "Workspace.swift",
    "Tuist.swift",
    "Tuist/**",
    "Package.swift",
    "ArchTests/**",
    "App/Resources/Info.plist",
    "**/*.entitlements",
)

_PROJECT_RULE_BEHAVIOUR_GLOBS: tuple[str, ...] = (
    "PROJECT_RULES.md",
    ".agents/rules/**",
)

_UNMATCHED_NATIVE_SENTINEL_GLOBS: frozenset[str] = frozenset(
    {
        "konsist-test/**",
        "Project.swift",
        "Tuist.swift",
        "ArchTests/**",
        "**/*.entitlements",
        "PROJECT_RULES.md",
    }
)


def _load_project_charter() -> ModuleType:
    name = "project_charter"
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if (
            existing_file
            and Path(existing_file).resolve() == PROJECT_CHARTER_SCRIPT.resolve()
        ):
            return existing
    spec = importlib.util.spec_from_file_location(name, str(PROJECT_CHARTER_SCRIPT))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _clean_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test Engineer"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Engineer"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(repo: Path, files: dict[str, str]) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "--all")
    _git(repo, "commit", "-q", "-m", "[TEST] Seed charter fixture")
    return repo


def _tracked_files(repo: Path) -> list[str]:
    result = _git(repo, "ls-files")
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _run_charter_cli(
    *args: str,
    home_dir: Path,
) -> subprocess.CompletedProcess[str]:
    env = _clean_git_env({"HOME": str(home_dir), "REAL_HOME": str(home_dir)})
    return subprocess.run(
        [sys.executable, str(PROJECT_CHARTER_SCRIPT), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _snapshot_directory(root: Path) -> dict[str, str] | None:
    if not root.exists():
        return None
    transient_names = {"quality_active.json", ".quality_active.lock"}
    snapshot: dict[str, str] = {}
    for entry in sorted(root.rglob("*")):
        name = entry.name
        if (
            name in transient_names
            or name.endswith((".lock", ".tmp"))
            or name.startswith(".tmp-")
        ):
            continue
        rel = entry.relative_to(root).as_posix()
        try:
            if entry.is_dir():
                snapshot[f"{rel}/"] = "dir"
            elif entry.is_file():
                digest = hashlib.sha256(entry.read_bytes()).hexdigest()
                snapshot[rel] = digest
        except FileNotFoundError:
            continue
    return snapshot


def _snapshot_repo_worktree(repo: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for entry in sorted(repo.rglob("*")):
        rel = entry.relative_to(repo).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        if entry.is_file():
            snapshot[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
    return snapshot


def test_kfhm_hp_01_android_native_charter_init_globs(tmp_path: Path) -> None:
    """[KFHM-HP-01] [Tier C - Integration] Charter init detects standalone Android Native globs."""
    pc = _load_project_charter()
    isolated_home = tmp_path / "home"
    isolated_home.mkdir()

    android_repo = _init_git_repo(
        tmp_path / "android_native_repo",
        {
            "build.gradle.kts": "plugins {}\n",
            "settings.gradle.kts": 'rootProject.name = "wallet"\n',
            "gradle/libs.versions.toml": "[versions]\nkotlin = '2.0.0'\n",
            "buildSrc/src/main/kotlin/Build.kt": "object BuildConfig\n",
            "app/build.gradle.kts": "android {}\n",
            "app/proguard-rules.pro": "-keep class com.example.** { *; }\n",
            "app/src/main/AndroidManifest.xml": "<manifest/>\n",
            "konsist-test/src/test/kotlin/ArchTest.kt": "class ArchTest\n",
            "packages/wallet/api/wallet.api": "public final class Wallet {}\n",
            "features/pay/api/pay.api": "public final class Pay {}\n",
            "PROJECT_RULES.md": "# Project Rules\n",
            ".agents/rules/mobile.md": "# Mobile Rules\n",
        },
    )

    proc = _run_charter_cli("init", "--repo", str(android_repo), home_dir=isolated_home)
    assert proc.returncode == 0, f"charter init failed: {proc.stderr}"

    charter_path = android_repo / ".agents" / "config" / "charter.json"
    assert charter_path.is_file()
    charter = pc.parse_charter(charter_path.read_text(encoding="utf-8"))
    assert charter.tier == "client-production"

    for glob in _ANDROID_NATIVE_GLOBS:
        assert glob in charter.load_bearing_paths, (
            f"missing Android load-bearing glob {glob!r} in {charter.load_bearing_paths}"
        )
    for glob in _PROJECT_RULE_BEHAVIOUR_GLOBS:
        assert glob in charter.behaviour_doc_paths, (
            f"missing behaviour doc glob {glob!r} in {charter.behaviour_doc_paths}"
        )

    assert set(_IOS_NATIVE_GLOBS).isdisjoint(set(charter.load_bearing_paths))

    tracked = _tracked_files(android_repo)
    for glob in charter.load_bearing_paths + charter.behaviour_doc_paths:
        assert any(pc.path_matches(glob, rel) for rel in tracked), (
            f"emitted glob {glob!r} matches no tracked file"
        )


def test_kfhm_hp_02_ios_native_charter_init_globs(tmp_path: Path) -> None:
    """[KFHM-HP-02] [Tier C - Integration] Charter init detects standalone iOS Native globs."""
    pc = _load_project_charter()
    isolated_home = tmp_path / "home"
    isolated_home.mkdir()

    ios_repo = _init_git_repo(
        tmp_path / "ios_native_repo",
        {
            "Project.swift": "import ProjectDescription\n",
            "Workspace.swift": "import ProjectDescription\n",
            "Tuist.swift": "import ProjectDescription\n",
            "Tuist/Package.swift": "// swift-tools-version: 5.9\n",
            "Package.swift": "// swift-tools-version: 5.9\n",
            "ArchTests/LayerTests.swift": "final class LayerTests {}\n",
            "App/Resources/Info.plist": "<plist version='1.0'/>\n",
            "App/Signing/Wallet.entitlements": "<plist version='1.0'/>\n",
        },
    )

    proc = _run_charter_cli("init", "--repo", str(ios_repo), home_dir=isolated_home)
    assert proc.returncode == 0, f"charter init failed: {proc.stderr}"

    charter_path = ios_repo / ".agents" / "config" / "charter.json"
    assert charter_path.is_file()
    charter = pc.parse_charter(charter_path.read_text(encoding="utf-8"))
    assert charter.tier == "client-production"

    for glob in _IOS_NATIVE_GLOBS:
        assert glob in charter.load_bearing_paths, (
            f"missing iOS load-bearing glob {glob!r} in {charter.load_bearing_paths}"
        )

    assert set(_ANDROID_NATIVE_GLOBS).isdisjoint(set(charter.load_bearing_paths))

    tracked = _tracked_files(ios_repo)
    for glob in charter.load_bearing_paths + charter.behaviour_doc_paths:
        assert any(pc.path_matches(glob, rel) for rel in tracked), (
            f"emitted glob {glob!r} matches no tracked file"
        )


@pytest.mark.parametrize(
    ("stack_name", "files", "expected_tier", "required_load_bearing", "required_docs"),
    [
        (
            "rust",
            {"Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n'},
            "client-production",
            {"Cargo.toml"},
            set(),
        ),
        (
            "python",
            {"pyproject.toml": '[project]\nname = "demo"\nversion = "0.1.0"\n'},
            "client-production",
            {"pyproject.toml"},
            set(),
        ),
        (
            "flutter",
            {
                "pubspec.yaml": "name: demo_flutter\n",
                "android/app/build.gradle": "android {}\n",
                "ios/Runner/Info.plist": "<plist version='1.0'/>\n",
            },
            "client-production",
            {"pubspec.yaml", "android/app/build.gradle*", "ios/Runner/Info.plist"},
            set(),
        ),
        (
            "oss_plugin",
            {
                "plugin.json": '{"name": "demo-kit"}\n',
                "rules/CRITICAL_RULES.md": "# Rules\n",
                "skills/a/SKILL.md": "---\nname: a\ndescription: demo\n---\n",
            },
            "oss",
            {"plugin.json", "rules/**"},
            {"skills/**/*.md", "rules/**/*.md"},
        ),
    ],
)
def test_kfhm_ec_01_cross_stack_charter_emits_zero_unmatched_mobile_globs(
    tmp_path: Path,
    stack_name: str,
    files: dict[str, str],
    expected_tier: str,
    required_load_bearing: set[str],
    required_docs: set[str],
) -> None:
    """[KFHM-EC-01] [Tier C - Integration] Non-native repos emit zero unmatched native globs."""
    pc = _load_project_charter()
    repo = _init_git_repo(tmp_path / f"{stack_name}_repo", files)

    doc = pc.scaffold_charter(repo)
    charter = pc.parse_charter(json.dumps(doc))
    assert charter.tier == expected_tier

    emitted_load_bearing = set(charter.load_bearing_paths)
    emitted_docs = set(charter.behaviour_doc_paths)
    emitted_all = emitted_load_bearing | emitted_docs

    assert required_load_bearing.issubset(emitted_load_bearing)
    assert required_docs.issubset(emitted_docs)
    assert _UNMATCHED_NATIVE_SENTINEL_GLOBS.isdisjoint(emitted_all)
    assert set(_ANDROID_NATIVE_GLOBS).isdisjoint(emitted_load_bearing)
    assert set(_IOS_NATIVE_GLOBS).isdisjoint(emitted_load_bearing)
    assert set(_PROJECT_RULE_BEHAVIOUR_GLOBS).isdisjoint(emitted_docs)

    tracked = _tracked_files(repo)
    for glob in charter.load_bearing_paths + charter.behaviour_doc_paths:
        assert any(pc.path_matches(glob, rel) for rel in tracked), (
            f"stack {stack_name}: emitted glob {glob!r} matches no tracked file"
        )


def test_kfhm_ar_01_tmp_path_live_store_sentinel(tmp_path: Path) -> None:
    """[KFHM-AR-01] [Tier C - Integration] Charter CLI writes stay strictly inside tmp_path."""
    simulated_real_home = tmp_path / "simulated_real_home"
    simulated_real_home.mkdir()
    checkout_state_dir = REPO_ROOT / ".devtool" / "state"

    tmp_repo = _init_git_repo(
        tmp_path / "sentinel_ios_repo",
        {
            "Package.swift": "// swift-tools-version: 5.9\n",
            "App.entitlements": "<plist version='1.0'/>\n",
            "PROJECT_RULES.md": "# Rules\n",
        },
    )

    state_before = _snapshot_directory(checkout_state_dir)
    home_before = _snapshot_directory(simulated_real_home)
    repo_before = _snapshot_repo_worktree(tmp_repo)

    init_proc = _run_charter_cli(
        "init", "--repo", str(tmp_repo), home_dir=simulated_real_home
    )
    validate_proc = _run_charter_cli(
        "validate", "--repo", str(tmp_repo), home_dir=simulated_real_home
    )
    show_proc = _run_charter_cli(
        "show", "--repo", str(tmp_repo), "--json", home_dir=simulated_real_home
    )

    assert init_proc.returncode == 0, init_proc.stderr
    assert validate_proc.returncode == 0, validate_proc.stderr
    assert show_proc.returncode == 0, show_proc.stderr

    shown = json.loads(show_proc.stdout)
    assert shown["present"] is True
    assert shown["tier"] == "client-production"
    assert "Package.swift" in shown["load_bearing_paths"]
    assert "**/*.entitlements" in shown["load_bearing_paths"]
    assert "PROJECT_RULES.md" in shown["behaviour_doc_paths"]

    repo_after = _snapshot_repo_worktree(tmp_repo)
    added_or_changed = {
        path for path, digest in repo_after.items() if repo_before.get(path) != digest
    }
    assert added_or_changed == {".agents/config/charter.json"}
    assert set(repo_before.keys()).issubset(set(repo_after.keys()))

    assert _snapshot_directory(checkout_state_dir) == state_before
    assert _snapshot_directory(simulated_real_home) == home_before


def test_kfhm_candidate_glob_tuple_contract_and_root_entitlements(
    tmp_path: Path,
) -> None:
    """Verify public tuple order, Groovy Gradle globs, and root/nested entitlements."""
    pc = _load_project_charter()

    assert isinstance(pc.CANDIDATE_LOAD_BEARING_GLOBS, tuple)
    assert isinstance(pc.CANDIDATE_BEHAVIOUR_DOC_GLOBS, tuple)
    assert len(pc.CANDIDATE_LOAD_BEARING_GLOBS) == len(
        set(pc.CANDIDATE_LOAD_BEARING_GLOBS)
    )
    assert len(pc.CANDIDATE_BEHAVIOUR_DOC_GLOBS) == len(
        set(pc.CANDIDATE_BEHAVIOUR_DOC_GLOBS)
    )

    ios_plist_idx = pc.CANDIDATE_LOAD_BEARING_GLOBS.index("ios/Runner/Info.plist")
    expected_tail = _ANDROID_NATIVE_GLOBS + _IOS_NATIVE_GLOBS
    assert pc.CANDIDATE_LOAD_BEARING_GLOBS[ios_plist_idx + 1 :] == expected_tail

    agents_idx = pc.CANDIDATE_BEHAVIOUR_DOC_GLOBS.index("AGENTS.md")
    assert (
        pc.CANDIDATE_BEHAVIOUR_DOC_GLOBS[agents_idx + 1 :]
        == _PROJECT_RULE_BEHAVIOUR_GLOBS
    )

    groovy_repo = _init_git_repo(
        tmp_path / "groovy_and_root_entitlements",
        {
            "build.gradle": "allprojects {}\n",
            "settings.gradle": "rootProject.name = 'legacy'\n",
            "app/build.gradle": "android {}\n",
            "RootApp.entitlements": "<plist version='1.0'/>\n",
        },
    )
    doc = pc.scaffold_charter(groovy_repo)
    assert doc["load_bearing_paths"] == [
        "build.gradle*",
        "settings.gradle*",
        "app/build.gradle*",
        "**/*.entitlements",
    ]
    custom_doc = pc.scaffold_charter(groovy_repo, tier="greenfield")
    assert custom_doc["tier"] == "greenfield"
    assert pc.path_matches("**/*.entitlements", "RootApp.entitlements") is True
    assert (
        pc.path_matches("**/*.entitlements", "Targets/App/Resources/Prod.entitlements")
        is True
    )
    assert (
        pc.path_matches("**/*.entitlements", "App/Signing/App.entitlements.bak")
        is False
    )

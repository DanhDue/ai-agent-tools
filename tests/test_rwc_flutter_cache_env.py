"""Tests for shared Flutter/Android/iOS toolchain homes and the combined toolchain env hook."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
HOMES = {
    "PUB_CACHE": ".pub-cache",
    "FVM_CACHE_PATH": "fvm",
    "GRADLE_USER_HOME": ".gradle",
    "ANDROID_HOME": "Library/Android/sdk",
    "ANDROID_SDK_ROOT": "Library/Android/sdk",
    "CP_HOME_DIR": ".cocoapods",
}
CLEARED = (
    *HOMES,
    "JAVA_HOME",
    "REAL_HOME",
    "CARGO_HOME",
    "RUSTUP_HOME",
    "RUSTC_WRAPPER",
)


def _import(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


ws = _import(SCRIPTS_DIR, "_worktree_storage")
rtc = _import(DEV_IMPL_SCRIPTS, "run_task_checks")
vpr = _import(QC_SCRIPTS, "verify_polyglot_registry")
agy = _import(SCRIPTS_DIR, "agy_dispatch")


@pytest.fixture(autouse=True)
def _clear(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in CLEARED:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ws, "_system_java_home", lambda: None)


@pytest.fixture()
def homes(tmp_path: Path) -> dict[str, Path]:
    """A real home holding every shared toolchain dir and a profile home of symlinks."""
    real = tmp_path / "real"
    profile = real / "antigravity_homes" / "p1"
    profile.mkdir(parents=True)
    for rel in set(HOMES.values()):
        (real / rel).mkdir(parents=True, exist_ok=True)
        link = profile / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.exists():
            depth = rel.count("/")
            link.symlink_to("../" * (depth + 2) + rel)
    return {"real": real, "profile": profile}


def _profile_env(homes: dict[str, Path], **extra: str) -> dict[str, str]:
    env = {"HOME": str(homes["profile"]), "PATH": "/usr/bin:/bin"}
    env.update(extra)
    return env


class TestFlutterHomes:
    def test_profile_symlink_spellings_become_canonical(
        self, homes: dict[str, Path]
    ) -> None:
        spelled = {key: str(homes["profile"] / rel) for key, rel in HOMES.items()}

        out = ws.build_flutter_cache_env(_profile_env(homes, **spelled))

        for key, rel in HOMES.items():
            assert out[key] == str(homes["real"] / rel), key

    def test_unset_homes_default_to_real_home(self, homes: dict[str, Path]) -> None:
        out = ws.build_flutter_cache_env(_profile_env(homes))

        for key, rel in HOMES.items():
            assert out[key] == str(homes["real"] / rel), key

    def test_deliberate_override_is_kept(
        self, homes: dict[str, Path], tmp_path: Path
    ) -> None:
        custom = tmp_path / "ci-pub-cache"
        custom.mkdir()

        out = ws.build_flutter_cache_env(_profile_env(homes, PUB_CACHE=str(custom)))

        assert out["PUB_CACHE"] == str(custom)

    def test_missing_dirs_are_not_invented(self, tmp_path: Path) -> None:
        out = ws.build_flutter_cache_env({"HOME": str(tmp_path), "PATH": "/usr/bin"})

        assert not any(key in out for key in HOMES)

    def test_input_env_is_not_mutated(self, homes: dict[str, Path]) -> None:
        base = _profile_env(homes)

        ws.build_flutter_cache_env(base)

        assert base == _profile_env(homes)


class TestJavaHome:
    def test_unset_java_home_is_filled_from_system(
        self, homes: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        jdk = tmp_path / "jdk"
        jdk.mkdir()
        monkeypatch.setattr(ws, "_system_java_home", lambda: str(jdk))

        assert ws.build_flutter_cache_env(_profile_env(homes))["JAVA_HOME"] == str(jdk)

    def test_explicit_java_home_is_kept(
        self, homes: dict[str, Path], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ws, "_system_java_home", lambda: "/should/not/be/used")

        out = ws.build_flutter_cache_env(_profile_env(homes, JAVA_HOME="/opt/jbr"))

        assert out["JAVA_HOME"] == "/opt/jbr"

    def test_no_system_jdk_leaves_java_home_unset(self, homes: dict[str, Path]) -> None:
        assert "JAVA_HOME" not in ws.build_flutter_cache_env(_profile_env(homes))


def test_toolchain_env_combines_rust_flutter_and_job_limits(
    homes: dict[str, Path],
) -> None:
    (homes["real"] / ".cargo").mkdir()
    (homes["profile"] / ".cargo").symlink_to("../../.cargo")

    out = ws.build_toolchain_env(_profile_env(homes))
    no_limits = ws.build_toolchain_env(_profile_env(homes), job_limits=False)

    assert out["CARGO_HOME"] == str(homes["real"] / ".cargo")
    assert out["PUB_CACHE"] == str(homes["real"] / ".pub-cache")
    assert out.get("CARGO_BUILD_JOBS")
    assert "CARGO_BUILD_JOBS" not in no_limits
    assert "CARGO_INCREMENTAL" not in out


class TestHooks:
    @pytest.fixture()
    def profile_process(
        self, homes: dict[str, Path], monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, Path]:
        monkeypatch.setenv("HOME", str(homes["profile"]))
        monkeypatch.setenv("PUB_CACHE", str(homes["profile"] / ".pub-cache"))
        return homes

    def _expected(self, homes: dict[str, Path]) -> str:
        return str(homes["real"] / ".pub-cache")

    def test_agy_dispatch(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = agy._isolate_launch_env(tmp_path, dict(os.environ))

        assert env["PUB_CACHE"] == self._expected(profile_process)
        assert env["FVM_CACHE_PATH"] == str(profile_process["real"] / "fvm")

    def test_run_task_checks(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = rtc.kit_env(tmp_path, "fvm flutter test")

        assert env["PUB_CACHE"] == self._expected(profile_process)

    def test_verify_polyglot_flutter_provider(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = vpr._build_capability_env(
            ["fvm", "flutter", "analyze"], root=tmp_path, flutter_provider=True
        )

        assert env is not None
        assert env["PUB_CACHE"] == self._expected(profile_process)

    def test_verify_polyglot_other_providers_unchanged(self, tmp_path: Path) -> None:
        assert (
            vpr._build_capability_env(["uv", "sync"], {"A": "1"}, root=tmp_path) is None
        )

"""Tests for shared Python/ML cache homes and quality-only Python thread/offline limits."""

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
    "UV_CACHE_DIR": ".cache/uv",
    "HF_HOME": ".cache/huggingface",
    "TORCH_HOME": ".cache/torch",
    "UV_PYTHON_INSTALL_DIR": ".local/share/uv/python",
}
LIMITS = {
    "OMP_NUM_THREADS": "2",
    "VECLIB_MAXIMUM_THREADS": "2",
    "MKL_NUM_THREADS": "2",
    "TOKENIZERS_PARALLELISM": "false",
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
}
CLEARED = (
    *HOMES,
    *LIMITS,
    "D3NEXUS_PY_QUALITY_LIMITS",
    "REAL_HOME",
    "CARGO_HOME",
    "RUSTUP_HOME",
    "RUSTC_WRAPPER",
    "PUB_CACHE",
    "JAVA_HOME",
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
    """A real home holding every shared Python cache and a profile home of symlinks."""
    real = tmp_path / "real"
    profile = real / "antigravity_homes" / "p1"
    profile.mkdir(parents=True)
    for rel in HOMES.values():
        (real / rel).mkdir(parents=True, exist_ok=True)
        link = profile / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to("../" * (rel.count("/") + 2) + rel)
    return {"real": real, "profile": profile}


def _profile_env(homes: dict[str, Path], **extra: str) -> dict[str, str]:
    env = {"HOME": str(homes["profile"]), "PATH": "/usr/bin:/bin"}
    env.update(extra)
    return env


class TestPythonCacheHomes:
    def test_profile_symlink_spellings_become_canonical(
        self, homes: dict[str, Path]
    ) -> None:
        spelled = {key: str(homes["profile"] / rel) for key, rel in HOMES.items()}

        out = ws.build_python_cache_env(_profile_env(homes, **spelled))

        for key, rel in HOMES.items():
            assert out[key] == str(homes["real"] / rel), key

    def test_unset_homes_default_to_real_home(self, homes: dict[str, Path]) -> None:
        out = ws.build_python_cache_env(_profile_env(homes))

        for key, rel in HOMES.items():
            assert out[key] == str(homes["real"] / rel), key

    def test_explicit_real_home_wins_over_home_derivation(
        self, homes: dict[str, Path], tmp_path: Path
    ) -> None:
        other = tmp_path / "other-real"
        (other / ".cache" / "uv").mkdir(parents=True)

        out = ws.build_python_cache_env(_profile_env(homes, REAL_HOME=str(other)))

        assert out["UV_CACHE_DIR"] == str(other / ".cache" / "uv")
        assert "HF_HOME" not in out

    def test_deliberate_override_is_kept(
        self, homes: dict[str, Path], tmp_path: Path
    ) -> None:
        custom = tmp_path / "ci-hf"
        custom.mkdir()

        out = ws.build_python_cache_env(_profile_env(homes, HF_HOME=str(custom)))

        assert out["HF_HOME"] == str(custom)

    def test_missing_dirs_are_not_invented(self, tmp_path: Path) -> None:
        out = ws.build_python_cache_env({"HOME": str(tmp_path), "PATH": "/usr/bin"})

        assert not any(key in out for key in HOMES)

    def test_input_env_is_not_mutated(self, homes: dict[str, Path]) -> None:
        base = _profile_env(homes)

        ws.build_python_cache_env(base)

        assert base == _profile_env(homes)


class TestPythonQualityLimits:
    def test_defaults_are_applied_without_mutating_input(self) -> None:
        base = {"PATH": "/usr/bin"}

        out = ws.apply_python_quality_limits(base)

        for key, value in LIMITS.items():
            assert out[key] == value, key
        assert base == {"PATH": "/usr/bin"}

    def test_explicit_values_win(self) -> None:
        out = ws.apply_python_quality_limits(
            {"OMP_NUM_THREADS": "8", "HF_HUB_OFFLINE": "0"}
        )

        assert out["OMP_NUM_THREADS"] == "8"
        assert out["HF_HUB_OFFLINE"] == "0"
        assert out["VECLIB_MAXIMUM_THREADS"] == "2"

    def test_blank_value_counts_as_unset(self) -> None:
        assert (
            ws.apply_python_quality_limits({"OMP_NUM_THREADS": " "})["OMP_NUM_THREADS"]
            == "2"
        )

    def test_opt_out_leaves_env_untouched(self) -> None:
        base = {"D3NEXUS_PY_QUALITY_LIMITS": "0", "PATH": "/usr/bin"}

        assert ws.apply_python_quality_limits(base) == base


def test_toolchain_env_pins_python_homes_but_never_quality_limits(
    homes: dict[str, Path],
) -> None:
    out = ws.build_toolchain_env(_profile_env(homes))

    assert out["UV_CACHE_DIR"] == str(homes["real"] / ".cache" / "uv")
    assert out["TORCH_HOME"] == str(homes["real"] / ".cache" / "torch")
    assert not any(key in out for key in LIMITS)


class TestHooks:
    @pytest.fixture()
    def profile_process(
        self, homes: dict[str, Path], monkeypatch: pytest.MonkeyPatch
    ) -> dict[str, Path]:
        monkeypatch.setenv("HOME", str(homes["profile"]))
        monkeypatch.setenv("HF_HOME", str(homes["profile"] / ".cache" / "huggingface"))
        return homes

    def _hf(self, homes: dict[str, Path]) -> str:
        return str(homes["real"] / ".cache" / "huggingface")

    def test_agy_dispatch_pins_homes_without_limiting_inference(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = agy._isolate_launch_env(tmp_path, dict(os.environ))

        assert env["HF_HOME"] == self._hf(profile_process)
        assert env["UV_CACHE_DIR"] == str(profile_process["real"] / ".cache" / "uv")
        assert not any(key in env for key in LIMITS)

    def test_run_task_checks_pins_homes_and_applies_limits(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = rtc.kit_env(tmp_path, "uv run pytest -q")

        assert env["HF_HOME"] == self._hf(profile_process)
        for key, value in LIMITS.items():
            assert env[key] == value, key

    def test_verify_polyglot_python_provider_pins_homes_and_applies_limits(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = vpr._build_capability_env(
            ["uv", "run", "pytest", "-n", "4"], root=tmp_path, python_provider=True
        )

        assert env is not None
        assert env["HF_HOME"] == self._hf(profile_process)
        assert env["UV_NO_SYNC"] == "1"
        for key, value in LIMITS.items():
            assert env[key] == value, key

    def test_verify_polyglot_rust_provider_gets_homes_but_no_python_limits(
        self, profile_process: dict[str, Path], tmp_path: Path
    ) -> None:
        env = vpr._build_capability_env(
            ["cargo", "test"], root=tmp_path, rust_provider=True
        )

        assert env is not None
        assert env["HF_HOME"] == self._hf(profile_process)
        assert not any(key in env for key in LIMITS)

    def test_quality_limit_opt_out_reaches_capability_env(
        self,
        profile_process: dict[str, Path],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("D3NEXUS_PY_QUALITY_LIMITS", "0")

        env = vpr._build_capability_env(
            ["uv", "run", "mypy", "src"], root=tmp_path, python_provider=True
        )

        assert env is not None
        assert not any(key in env for key in LIMITS)

"""One Cargo compile mode per repository: config-aware cache env, warm-base, seeding and the validator hint."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
import importlib
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUST_QC = REPO_ROOT / "skills" / "rust-quality-check"
TEMPLATES = REPO_ROOT / "skills" / "setup_quality_check" / "resources" / "templates"
CARGO_KEYS = (
    "CARGO_INCREMENTAL",
    "CARGO_BUILD_INCREMENTAL",
    "CARGO_TARGET_DIR",
    "CARGO_BUILD_TARGET",
    "RUSTFLAGS",
    "RUSTC_WRAPPER",
    "SCCACHE_DIR",
    "SCCACHE_CACHE_SIZE",
    "SCCACHE_BASEDIRS",
    "D3NEXUS_SCCACHE",
)
OFF = "[build]\nincremental = false\n"
ON = "[build]\nincremental = true\n"


def _load_ws() -> ModuleType:
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module("_worktree_storage")


ws = _load_ws()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in CARGO_KEYS:
        monkeypatch.delenv(key, raising=False)


def _config(root: Path, text: str, name: str = "config.toml") -> None:
    (root / ".cargo").mkdir(parents=True, exist_ok=True)
    (root / ".cargo" / name).write_text(text, encoding="utf-8")


@pytest.fixture()
def host(tmp_path: Path) -> dict[str, Path]:
    """A repo with one slot worktree, a home without Cargo config and a fake sccache."""
    repo = tmp_path / "repo"
    slot = repo / ".worktrees" / "epic-slot-1"
    slot.mkdir(parents=True)
    (repo / ".git").mkdir()
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sccache = bin_dir / "sccache"
    sccache.write_text('#!/bin/sh\nexec "$@"\n', encoding="utf-8")
    sccache.chmod(0o755)
    return {"repo": repo, "slot": slot, "home": home, "sccache": sccache}


def _env(host: dict[str, Path], **extra: str) -> dict[str, str]:
    path = f"{host['sccache'].parent}:/usr/bin:/bin"
    return {"HOME": str(host["home"]), "PATH": path, **extra}


class TestCacheEnvReadsCargoConfig:
    @pytest.mark.parametrize(
        ("repo_config", "slot_config", "extra", "wrapped"),
        [
            pytest.param(OFF, None, {}, True, id="repo_config_reaches_the_slot"),
            pytest.param(None, OFF, {}, True, id="slot_config"),
            pytest.param(OFF, ON, {}, False, id="nearest_config_wins"),
            pytest.param(ON, None, {}, False, id="config_on"),
            pytest.param(
                OFF, None, {"CARGO_INCREMENTAL": "1"}, False, id="env_beats_config"
            ),
            pytest.param(
                OFF,
                None,
                {"CARGO_BUILD_INCREMENTAL": "true"},
                False,
                id="build_env_beats_config",
            ),
            pytest.param(
                OFF, None, {"D3NEXUS_SCCACHE": "0"}, False, id="opt_out_is_kept"
            ),
            pytest.param(
                "[build]\njobs = 2\n", None, {}, False, id="config_without_the_key"
            ),
            pytest.param("[build\n", None, {}, False, id="broken_config_is_ignored"),
        ],
    )
    def test_wrapper_follows_the_mode_cargo_uses(
        self,
        host: dict[str, Path],
        repo_config: str | None,
        slot_config: str | None,
        extra: dict[str, str],
        wrapped: bool,
    ) -> None:
        if repo_config is not None:
            _config(host["repo"], repo_config)
        if slot_config is not None:
            _config(host["slot"], slot_config)

        out = ws.build_rust_cache_env(_env(host, **extra), cwd=host["slot"])

        assert ("RUSTC_WRAPPER" in out) is wrapped

    def test_default_limit_is_20g_and_an_explicit_one_is_kept(
        self, host: dict[str, Path]
    ) -> None:
        _config(host["repo"], OFF)

        default = ws.build_rust_cache_env(_env(host), cwd=host["slot"])
        chosen = ws.build_rust_cache_env(
            _env(host, SCCACHE_CACHE_SIZE="8G"), cwd=host["slot"]
        )

        assert default["SCCACHE_CACHE_SIZE"] == "20G"
        assert chosen["SCCACHE_CACHE_SIZE"] == "8G"


class TestWarmBaseUsesTheRepositoryMode:
    @pytest.mark.parametrize(
        ("config", "expected"),
        [
            pytest.param(OFF, None, id="config_wins_over_the_shell"),
            pytest.param(None, "1", id="without_config_the_shell_decides"),
        ],
    )
    def test_shell_override_does_not_reach_the_base(
        self,
        host: dict[str, Path],
        monkeypatch: pytest.MonkeyPatch,
        config: str | None,
        expected: str | None,
    ) -> None:
        if config is not None:
            _config(host["repo"], config)
        monkeypatch.setenv("CARGO_INCREMENTAL", "1")
        seen: dict[str, Any] = {}

        def fake_run(argv: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            seen.update(kw["env"])
            return subprocess.CompletedProcess(argv, 0)

        monkeypatch.setattr(ws.subprocess, "run", fake_run)

        assert ws._default_warm_runner(("cargo", "build"), host["repo"]) == 0
        assert seen.get("CARGO_INCREMENTAL") == expected


class TestSeededTargetLeavesIncrementalBehind:
    PROFILES = ("debug", "aarch64-apple-ios/debug")

    @pytest.mark.parametrize(
        ("config", "kept"),
        [
            pytest.param(OFF, False, id="mode_off_drops_it"),
            pytest.param(None, True, id="default_mode_keeps_it"),
        ],
    )
    def test_clone(self, host: dict[str, Path], config: str | None, kept: bool) -> None:
        if config is not None:
            _config(host["repo"], config)
        for profile in self.PROFILES:
            for sub in ("incremental/app-1", "deps"):
                folder = host["repo"] / "target" / profile / sub
                folder.mkdir(parents=True)
                (folder / "unit.o").write_text("x", encoding="utf-8")

        result = ws.clone_apfs_tree_safe(
            host["repo"] / "target", host["slot"] / "target"
        )

        assert result.status in ("cloned", "copied_fallback")
        for profile in self.PROFILES:
            clone = host["slot"] / "target" / profile
            assert (clone / "incremental").exists() is kept
            assert (clone / "deps" / "unit.o").is_file()
            source = host["repo"] / "target" / profile
            assert (source / "incremental" / "app-1" / "unit.o").is_file()


class TestValidatorHint:
    @pytest.mark.parametrize(
        ("config", "workspace", "warns"),
        [
            pytest.param(None, True, True, id="missing"),
            pytest.param(ON, True, True, id="on"),
            pytest.param(OFF, True, False, id="off"),
            pytest.param(None, False, False, id="no_cargo_workspace"),
        ],
    )
    def test_warning_never_changes_the_verdict(
        self, tmp_path: Path, config: str | None, workspace: bool, warns: bool
    ) -> None:
        manifest = tmp_path / ".agents" / "quality" / "rust-quality.json"
        manifest.parent.mkdir(parents=True)
        shutil.copy(
            RUST_QC / "resources" / "fixtures" / "valid_rust_quality.json", manifest
        )
        if workspace:
            (tmp_path / "Cargo.toml").write_text("[workspace]\n", encoding="utf-8")
        if config is not None:
            _config(tmp_path, config)
        script = RUST_QC / "resources" / "scripts" / "validate_rust_quality.py"

        proc = subprocess.run(
            [sys.executable, str(script), str(manifest), "--profile", "pr"],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "CARGO_HOME": str(tmp_path / "no-cargo-home")},
        )

        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.startswith("PASS:")
        assert ("rust-build-cache.md" in proc.stderr) is warns


def test_templates_carry_the_standard_values(host: dict[str, Path]) -> None:
    _config(host["repo"], (TEMPLATES / "cargo-config.template.toml").read_text())
    snippet = TEMPLATES / "zshenv-rust.template.sh"

    assert ws.cargo_config_incremental(host["repo"], {}) is False
    proc = subprocess.run(
        ["sh", "-c", f'. "{snippet}"; echo "$SCCACHE_CACHE_SIZE"'],
        env=_env(host),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == ws.SCCACHE_CACHE_SIZE_DEFAULT


CRATES = {
    "Cargo.toml": '[workspace]\nresolver = "2"\nmembers = ["crates/*"]\n',
    "crates/where/src/lib.rs": (
        'pub fn dir() -> &\'static str { env!("CARGO_MANIFEST_DIR") }\n'
    ),
    "crates/app/src/main.rs": (
        'fn main() { println!("{}|{}", tag::tag(), r#where::dir()); }\n'
    ),
}


def _write_workspace(root: Path, tag: str) -> None:
    files = dict(CRATES)
    files["crates/tag/src/lib.rs"] = f'pub fn tag() -> &\'static str {{ "{tag}" }}\n'
    for name in ("where", "tag", "app"):
        deps = (
            'where = { path = "../where" }\ntag = { path = "../tag" }\n'
            if name == "app"
            else ""
        )
        files[f"crates/{name}/Cargo.toml"] = (
            f'[package]\nname = "{name}"\nversion = "0.1.0"\nedition = "2021"\n'
            f"[dependencies]\n{deps}"
        )
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


@pytest.fixture()
def private_sccache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, str]]:
    """Settings for an sccache server of this test alone; the shared one is not touched."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    extra = {
        "SCCACHE_SERVER_PORT": port,
        "SCCACHE_DIR": str(tmp_path / "sccache"),
        "SCCACHE_CACHE_SIZE": "1G",
        "D3NEXUS_SCCACHE": "1",
    }
    yield extra
    subprocess.run(
        ["sccache", "--stop-server"],
        env={**os.environ, **extra},
        capture_output=True,
        check=False,
    )


@pytest.mark.skipif(
    shutil.which("cargo") is None or shutil.which("sccache") is None,
    reason="cargo or sccache is not installed",
)
def test_two_worktrees_building_at_once_never_share_a_path_or_a_source(
    tmp_path: Path, private_sccache: dict[str, str]
) -> None:
    """`env!("CARGO_MANIFEST_DIR")` of one worktree must not reach the binary of another.

    A worktree path in `SCCACHE_BASEDIRS` makes sccache serve one worktree's library to
    the other. The kit lists only the repository root, which keeps the paths apart."""
    repo = tmp_path.resolve() / "repo"
    (repo / ".git").mkdir(parents=True)
    slots = [repo / ".worktrees" / f"epic-slot-{n}" for n in (1, 2)]

    def build(slot: Path) -> str:
        env = ws.build_rust_cache_env({**os.environ, **private_sccache}, cwd=slot)
        assert Path(env["RUSTC_WRAPPER"]).name == "sccache"
        subprocess.run(
            ["cargo", "build", "-q", "--offline"],
            cwd=slot,
            env=env,
            check=True,
            capture_output=True,
        )
        app = slot / "target" / "debug" / "app"
        return subprocess.run(
            [str(app)], capture_output=True, text=True, check=True
        ).stdout.strip()

    for tags in (("same", "same"), ("one", "two"), ("same", "same")):
        for slot, tag in zip(slots, tags, strict=True):
            shutil.rmtree(slot, ignore_errors=True)
            _write_workspace(slot, tag)
        with ThreadPoolExecutor(max_workers=2) as pool:
            printed = list(pool.map(build, slots))
        assert printed == [
            f"{tag}|{slot / 'crates' / 'where'}"
            for slot, tag in zip(slots, tags, strict=True)
        ]

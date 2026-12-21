"""Tier C1 integration tests for Task 02: Pool mount symlink guard & mobile quality provider parity.

Covers BDD Scenarios:
- QPBS-HP-02: validate_pool_mounts accepts cow_copy on mutable build dirs and scaffold_quality_manifest
  emits heavy_capabilities and iOS ArchTests cow_copy mounts
- QPBS-EC-02: Mobile validators reject docs and .devtool paths inside capability_cache.test.closure
  while sweeping only aged non-symlink *.profraw files
- QPBS-ST-02: validate_flutter_quality run_capabilities transitions from PASS to BLOCKED when
  explicit 12 GiB disk headroom guard is enabled and free space drops below 12 GiB
- QPBS-AR-02: validate_pool_mounts forbids mode symlink on mutable build, lock, and coverage
  directories while permitting symlink on read-only package stores
- QPBS-FR-02: Mobile preflight reports low_disk_space cleanly when disk usage is below 12 GiB
  and handles permission errors during profraw sweep without crashing
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
QC_SCRIPTS_DIR = SKILLS_DIR / "quality_check" / "resources" / "scripts"
ANDROID_SCRIPTS_DIR = SKILLS_DIR / "android-quality-check" / "resources" / "scripts"
IOS_SCRIPTS_DIR = SKILLS_DIR / "ios-quality-check" / "resources" / "scripts"
FLUTTER_SCRIPTS_DIR = SKILLS_DIR / "flutter-quality-check" / "resources" / "scripts"
SCAFFOLD_SCRIPTS_DIR = SKILLS_DIR / "setup_quality_check" / "resources" / "scripts"

for _script_dir in (
    QC_SCRIPTS_DIR,
    ANDROID_SCRIPTS_DIR,
    IOS_SCRIPTS_DIR,
    FLUTTER_SCRIPTS_DIR,
    SCAFFOLD_SCRIPTS_DIR,
):
    if str(_script_dir) not in sys.path:
        sys.path.insert(0, str(_script_dir))

import _provider_manifest_common as pmc  # noqa: E402
import scaffold_quality_manifest as scaffolder  # noqa: E402
import validate_android_quality as android_q  # noqa: E402
import validate_flutter_quality as flutter_q  # noqa: E402
import validate_ios_quality as ios_q  # noqa: E402
import validate_quality_contract as qc_contract  # noqa: E402

_DiskUsage = namedtuple("_DiskUsage", ["total", "used", "free"])
_GIB = 1024**3


def _fake_usage(free_gib: float) -> Any:
    total = int(100 * _GIB)
    free = int(free_gib * _GIB)
    return _DiskUsage(total=total, used=max(0, total - free), free=free)


def _set_mtime_age(path: Path, age_seconds: float) -> None:
    target_ts = time.time() - age_seconds
    os.utime(path, (target_ts, target_ts))


def _git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _init_flutter_repo(repo: Path) -> str:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "qpbs@example.invalid")
    _git(repo, "config", "user.name", "QPBS Tester")
    (repo / ".gitignore").write_text("build/\n*.profraw\n", encoding="utf-8")
    (repo / "pubspec.yaml").write_text("name: demo_flutter\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init flutter repo")
    return _git(repo, "rev-parse", "HEAD")


def _minimal_mobile_config(stack: str, *, closure: list[str]) -> dict[str, Any]:
    if stack == "android":
        caps: dict[str, Any] = {
            "format": ["./gradlew", "spotlessCheck"],
            "lint": ["./gradlew", "detekt"],
            "architecture": ["./gradlew", ":konsist-test:test"],
            "test": ["./gradlew", "testDebugUnitTest"],
            "coverage": {
                "command": ["./gradlew", "jacocoTestReport"],
                "threshold": 0.8,
            },
        }
        epic_caps = ["format", "lint", "architecture", "test", "coverage"]
    elif stack == "ios":
        caps = {
            "format": ["swiftformat", "--lint", "."],
            "lint": ["swiftlint", "lint"],
            "architecture": ["swift", "test", "--package-path", "ArchTests"],
            "boundaries": ["./scripts/check_module_boundaries.sh"],
            "test": ["swift", "test"],
            "coverage": {"command": ["./scripts/cov.sh"], "threshold": 0.8},
        }
        epic_caps = ["format", "lint", "architecture", "boundaries", "test", "coverage"]
    else:
        caps = {
            "format": ["./scripts/dartfmt.sh"],
            "analyze": ["fvm", "flutter", "analyze"],
            "boundaries": ["./scripts/check_module_boundaries.sh"],
            "test": ["melos", "run", "test"],
            "coverage": {"command": ["./scripts/cov.sh"], "threshold": 0.8},
        }
        epic_caps = ["format", "analyze", "boundaries", "test", "coverage"]

    return {
        "schema_version": 1,
        "capabilities": caps,
        "profiles": {
            "pr": ["format", "test"],
            "epic": epic_caps,
        },
        "capability_cache": {
            "test": {
                "closure": closure,
                "artifacts": [],
            }
        },
    }


def test_qpbs_ar_02_forbids_symlink_on_mutable_build_dirs() -> None:
    """[QPBS-AR-02] validate_pool_mounts forbids mode symlink on mutable build, lock, and coverage directories while permitting symlink on read-only package stores."""
    mutable_paths = [
        ".gradle",
        ".build",
        "ArchTests/.build",
        "build",
        "packages/*/.dart_tool",
        "target",
    ]
    readonly_paths = ["node_modules", "Pods"]
    pool_mounts = [
        {"path": path, "mode": "symlink"} for path in (*mutable_paths, *readonly_paths)
    ]

    findings = pmc.validate_pool_mounts(pool_mounts)

    assert len(findings) == len(mutable_paths), findings
    for idx, expected_path in enumerate(mutable_paths):
        finding = findings[idx]
        assert finding["code"] == "forbidden_symlink_pool_mount"
        assert finding["field"] == f"pool_mounts[{idx}].mode"
        assert expected_path in finding["message"]
        assert "cow_copy" in finding["message"]

    # Read-only package stores remain valid under mode='symlink'
    assert (
        pmc.validate_pool_mounts(
            [{"path": p, "mode": "symlink"} for p in readonly_paths]
        )
        == []
    )

    # Full registry validator also blocks forbidden symlink mounts
    reg_res = qc_contract.validate_registry(
        {
            "schema_version": 1,
            "providers": [
                {
                    "id": "ios-core",
                    "skill": "d3nexus:ios-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic"],
                }
            ],
            "pool_mounts": [{"path": "ArchTests/.build", "mode": "symlink"}],
        },
        "pr",
    )
    assert reg_res["status"] == "BLOCKED"
    assert any(
        f["code"] == "forbidden_symlink_pool_mount" for f in reg_res["findings"]
    ), reg_res["findings"]


def test_qpbs_hp_02_cow_copy_and_mobile_scaffolder_parity(tmp_path: Path) -> None:
    """[QPBS-HP-02] validate_pool_mounts accepts cow_copy on mutable build dirs and scaffold_quality_manifest emits heavy_capabilities and iOS ArchTests cow_copy mounts."""
    android_repo = tmp_path / "android_app"
    android_repo.mkdir()
    (android_repo / "build.gradle.kts").write_text("// android\n", encoding="utf-8")

    ios_repo = tmp_path / "ios_app"
    ios_repo.mkdir()
    (ios_repo / "Package.swift").write_text("// ios\n", encoding="utf-8")
    (ios_repo / "ArchTests").mkdir()

    ios_no_arch_repo = tmp_path / "ios_no_arch"
    ios_no_arch_repo.mkdir()
    (ios_no_arch_repo / "Package.swift").write_text("// ios\n", encoding="utf-8")

    flutter_repo = tmp_path / "flutter_app"
    flutter_repo.mkdir()
    (flutter_repo / "pubspec.yaml").write_text("name: flutter_app\n", encoding="utf-8")

    scaffolder.scaffold_quality_manifests(android_repo)
    scaffolder.scaffold_quality_manifests(ios_repo)
    scaffolder.scaffold_quality_manifests(ios_no_arch_repo)
    scaffolder.scaffold_quality_manifests(flutter_repo)

    android_manifest = json.loads(
        (android_repo / ".agents" / "quality" / "android-quality.json").read_text(
            encoding="utf-8"
        )
    )
    ios_manifest = json.loads(
        (ios_repo / ".agents" / "quality" / "ios-quality.json").read_text(
            encoding="utf-8"
        )
    )
    flutter_manifest = json.loads(
        (flutter_repo / ".agents" / "quality" / "flutter-quality.json").read_text(
            encoding="utf-8"
        )
    )

    for manifest in (android_manifest, ios_manifest, flutter_manifest):
        heavy = manifest.get("heavy_capabilities")
        assert isinstance(heavy, list) and len(heavy) > 0, manifest
        for cap in heavy:
            assert cap in manifest["capabilities"], (cap, manifest)

    assert "architecture" in ios_manifest["heavy_capabilities"]
    assert "test" in flutter_manifest["heavy_capabilities"]
    assert {"format", "lint", "bcv", "architecture", "test", "coverage"} <= set(
        android_manifest["heavy_capabilities"]
    )

    ios_registry = json.loads(
        (ios_repo / ".agents" / "quality" / "check_quality.json").read_text(
            encoding="utf-8"
        )
    )
    assert {
        "path": "ArchTests/.build",
        "mode": "cow_copy",
        "optional": True,
    } in ios_registry["pool_mounts"]

    ios_no_arch_registry = json.loads(
        (ios_no_arch_repo / ".agents" / "quality" / "check_quality.json").read_text(
            encoding="utf-8"
        )
    )
    assert all(
        m["path"] != "ArchTests/.build" for m in ios_no_arch_registry["pool_mounts"]
    )

    cow_mounts = [
        {"path": ".gradle", "mode": "cow_copy"},
        {"path": ".build", "mode": "cow_copy"},
        {"path": "ArchTests/.build", "mode": "cow_copy", "optional": True},
        {"path": ".dart_tool", "mode": "cow_copy"},
        {"path": "target", "mode": "cow_copy"},
    ]
    assert pmc.validate_pool_mounts(cow_mounts) == []
    assert pmc.validate_pool_mounts(ios_registry["pool_mounts"]) == []

    for profile in ("pr", "epic", "scheduled", "release"):
        assert (
            android_q.validate_android_config(android_manifest, profile)["status"]
            == "PASS"
        )
        assert ios_q.validate_ios_config(ios_manifest, profile)["status"] == "PASS"
        assert (
            flutter_q.validate_flutter_config(flutter_manifest, profile)["status"]
            == "PASS"
        )


def test_qpbs_ec_02_non_hermetic_test_closure_and_profraw_sweep(
    tmp_path: Path,
) -> None:
    """[QPBS-EC-02] Mobile validators reject docs and .devtool paths inside capability_cache.test.closure while sweeping only aged non-symlink *.profraw files."""
    dirty_closure = ["lib", "docs", ".devtool/epic"]
    clean_closure = ["lib", "test", "pubspec.yaml"]

    for stack, validator in (
        ("flutter", flutter_q.validate_flutter_config),
        ("android", android_q.validate_android_config),
        ("ios", ios_q.validate_ios_config),
    ):
        bad_res = validator(_minimal_mobile_config(stack, closure=dirty_closure), "pr")
        assert bad_res["status"] == "BLOCKED", (stack, bad_res)
        nh_findings = [
            f for f in bad_res["findings"] if f["code"] == "non_hermetic_test_closure"
        ]
        assert len(nh_findings) == 2, (stack, bad_res["findings"])
        assert {f["field"] for f in nh_findings} == {
            "capability_cache.test.closure[1]",
            "capability_cache.test.closure[2]",
        }

        good_res = validator(_minimal_mobile_config(stack, closure=clean_closure), "pr")
        assert good_res["status"] == "PASS", (stack, good_res)

    # Profraw sweep safety: aged regular file deleted; fresh file, symlink + target, and pruned target/ preserved
    scan_root = tmp_path / "scan_root"
    scan_root.mkdir()
    outside = tmp_path / "outside_secret.profraw"
    outside.write_text("external-data", encoding="utf-8")
    _set_mtime_age(outside, 300.0)

    stale = scan_root / "stale.profraw"
    stale.write_text("old-profraw", encoding="utf-8")
    _set_mtime_age(stale, 120.0)

    fresh = scan_root / "fresh.profraw"
    fresh.write_text("fresh-profraw", encoding="utf-8")
    _set_mtime_age(fresh, 2.0)

    link = scan_root / "link.profraw"
    link.symlink_to(outside)

    # Symlinked directory pointing outside must never be descended into
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()
    outside_dir_file = outside_dir / "keep.profraw"
    outside_dir_file.write_text("keep-me", encoding="utf-8")
    _set_mtime_age(outside_dir_file, 300.0)
    (scan_root / "linked_dir").symlink_to(outside_dir)

    # Concurrent Rust target/llvm-cov-target/*.profraw must be pruned and never touched
    rust_cov = scan_root / "target" / "llvm-cov-target" / "active.profraw"
    rust_cov.parent.mkdir(parents=True)
    rust_cov.write_text("rust-cov", encoding="utf-8")
    _set_mtime_age(rust_cov, 300.0)

    removed = pmc.sweep_stale_profraw(scan_root)

    assert removed == [stale]
    assert not stale.exists()
    assert fresh.is_file()
    assert link.is_symlink()
    assert outside.is_file() and outside.read_text(encoding="utf-8") == "external-data"
    assert outside_dir_file.is_file()
    assert rust_cov.is_file()


def test_qpbs_st_02_flutter_run_capabilities_disk_headroom_transition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[QPBS-ST-02] validate_flutter_quality run_capabilities transitions from PASS to BLOCKED when explicit 12 GiB disk headroom guard is enabled and free space drops below 12 GiB."""
    repo = tmp_path / "flutter_repo"
    sha = _init_flutter_repo(repo)
    isolated_tmp = tmp_path / "isolated_tmp"
    isolated_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(isolated_tmp))

    marker = repo / "test_ran.marker"
    test_cmd = [
        sys.executable,
        "-c",
        (
            "from pathlib import Path; "
            f"p = Path({str(marker)!r}); "
            "p.write_text(p.read_text(encoding='utf-8') + 'run\\n' if p.exists() else 'run\\n', encoding='utf-8')"
        ),
    ]
    config: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "format": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "test": test_cmd,
        },
        "profiles": {
            "pr": ["format", "test"],
        },
    }

    # Run 1: 20 GiB free -> PASS and executes test command
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _fake_usage(20.0))
    res_ok = flutter_q.run_capabilities(
        config=config,
        profile="pr",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
        min_free_gb=12.0,
    )
    assert res_ok["status"] == "PASS", res_ok
    assert marker.read_text(encoding="utf-8").splitlines() == ["run"]
    assert (
        qc_contract.validate_provider_result(
            res_ok,
            {
                "contract_version": 1,
                "profile": "pr",
                "repository_sha": sha,
                "provider_id": "flutter-core",
                "base_ref": "main",
            },
        )["status"]
        == "PASS"
    )

    # Run 2: 8 GiB free -> halts before executing test command and returns BLOCKED with low_disk_space
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _fake_usage(8.0))
    res_blocked = flutter_q.run_capabilities(
        config=config,
        profile="pr",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
        min_free_gb=12.0,
    )
    assert res_blocked["status"] == "BLOCKED", res_blocked
    assert any(b.get("code") == "low_disk_space" for b in res_blocked["blockers"]), (
        res_blocked["blockers"]
    )
    # Marker must still show only the first run (second test command never executed)
    assert marker.read_text(encoding="utf-8").splitlines() == ["run"]
    assert (
        qc_contract.validate_provider_result(
            res_blocked,
            {
                "contract_version": 1,
                "profile": "pr",
                "repository_sha": sha,
                "provider_id": "flutter-core",
                "base_ref": "main",
            },
        )["status"]
        == "PASS"
    )

    # Run 3: D3NEXUS_DISK_MIN_GB fallback in env when min_free_gb is omitted
    res_env_blocked = flutter_q.run_capabilities(
        config=config,
        profile="pr",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
        env={**os.environ, "TMPDIR": str(isolated_tmp), "D3NEXUS_DISK_MIN_GB": "12"},
    )
    assert res_env_blocked["status"] == "BLOCKED", res_env_blocked
    assert any(
        b.get("code") == "low_disk_space" for b in res_env_blocked["blockers"]
    ), res_env_blocked["blockers"]
    assert marker.read_text(encoding="utf-8").splitlines() == ["run"]


def test_qpbs_fr_02_mobile_preflight_low_disk_and_profraw_oserror(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[QPBS-FR-02] Mobile preflight reports low_disk_space cleanly when disk usage is below 12 GiB and handles permission errors during profraw sweep without crashing."""
    repo = tmp_path / "mobile_repo"
    repo.mkdir()
    unreadable = repo / "unreadable_dir"
    unreadable.mkdir()
    stale = repo / "old.profraw"
    stale.write_text("stale", encoding="utf-8")
    _set_mtime_age(stale, 120.0)

    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _fake_usage(5.0))

    unreadable.chmod(0o000)
    try:
        android_res = android_q.run_preflight(repo)
        ios_res = ios_q.run_preflight(repo)
        flutter_res = flutter_q.run_preflight(repo)
    finally:
        unreadable.chmod(0o755)

    for label, res in (
        ("android", android_res),
        ("ios", ios_res),
        ("flutter", flutter_res),
    ):
        assert res["status"] == "BLOCKED", (label, res)
        assert any(f["code"] == "low_disk_space" for f in res["findings"]), (
            label,
            res["findings"],
        )

    assert not stale.exists()
    assert android_res["swept_profraw"] == [str(stale)]
    assert ios_res["swept_profraw"] == []

    # Healthy disk -> PASS; disabled threshold (<= 0) -> None; missing nested path climbs to parent
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _fake_usage(25.0))
    ok_res = android_q.run_preflight(repo)
    assert ok_res == {"status": "PASS", "findings": [], "swept_profraw": []}
    assert (
        pmc.check_free_disk_headroom(repo / "nonexistent" / "sub", min_free_gb=12.0)
        is None
    )
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: _fake_usage(1.0))
    assert pmc.check_free_disk_headroom(repo, min_free_gb=0.0) is None

    # CLI --preflight flag with default and explicit --repo-root across Android, iOS, and Flutter
    scaffolder.scaffold_quality_manifests(repo, platforms=["android", "ios", "flutter"])
    explicit_root = tmp_path / "explicit_root"
    explicit_root.mkdir()
    for stack, script_dir in (
        ("android", ANDROID_SCRIPTS_DIR),
        ("ios", IOS_SCRIPTS_DIR),
        ("flutter", FLUTTER_SCRIPTS_DIR),
    ):
        stale_cli = repo / f"{stack}_cli_stale.profraw"
        stale_cli.write_text("cli-stale", encoding="utf-8")
        _set_mtime_age(stale_cli, 120.0)
        cli_proc = subprocess.run(
            [
                sys.executable,
                str(script_dir / f"validate_{stack}_quality.py"),
                str(repo / ".agents" / "quality" / f"{stack}-quality.json"),
                "--profile",
                "pr",
                "--preflight",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        parsed = json.loads(cli_proc.stdout)
        assert parsed["status"] in ("PASS", "BLOCKED")
        assert not stale_cli.exists()
        assert parsed["swept_profraw"] == [str(stale_cli)]

        stale_explicit = explicit_root / f"{stack}_explicit.profraw"
        stale_explicit.write_text("explicit-stale", encoding="utf-8")
        _set_mtime_age(stale_explicit, 120.0)
        cli_explicit = subprocess.run(
            [
                sys.executable,
                str(script_dir / f"validate_{stack}_quality.py"),
                str(repo / ".agents" / "quality" / f"{stack}-quality.json"),
                "--profile",
                "pr",
                "--preflight",
                "--repo-root",
                str(explicit_root),
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        parsed_explicit = json.loads(cli_explicit.stdout)
        assert parsed_explicit["status"] in ("PASS", "BLOCKED")
        assert not stale_explicit.exists()
        assert parsed_explicit["swept_profraw"] == [str(stale_explicit)]

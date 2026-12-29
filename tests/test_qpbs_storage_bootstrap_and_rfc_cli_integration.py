"""Tier C1 integration tests for Task 03: Rust non-debug sweep, Flutter FFI bootstrap & --rfc CLI alignment.

Covers BDD Scenarios:
- QPBS-HP-03: _worktree_storage sweeps stale non-debug Cargo profiles, bootstrap_worktree invokes
  ensure_bindings_flutter.sh, and sync_contracts accepts multi-value --rfc flags
- QPBS-EC-03: maybe_trigger_warm_base triggers on target size (with single-fire hysteresis per SHA)
  or stamp age while preserving fresh for legacy stamps without finished_at, and sync_contracts
  accepts mixed repeated and multi-value --rfc flags
- QPBS-ST-03: warm_base sweeps succeeded step hashes even when an optional Cargo step fails,
  honors D3NEXUS_WARM_SWEEP=0, and surfaces skipped sweep warnings via bootstrap-seed
- QPBS-AR-03: sweep_stale_rust_profiles respects symlinks, nested .cargo-lock holders, criterion
  baselines, and running Rust processes without touching target/debug
- QPBS-FR-03: validate_flutter_quality run_capabilities fails closed with BLOCKED when
  scripts/ensure_bindings_flutter.sh exits non-zero
"""

from __future__ import annotations

import fcntl
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
from types import ModuleType
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
STORAGE_PATH = REPO_ROOT / "scripts" / "_worktree_storage.py"
BOOTSTRAP_SCRIPT = (
    SKILLS_DIR
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "bootstrap_worktree.sh"
)
SYNC_SCRIPT = (
    SKILLS_DIR / "sync-shared-contracts" / "resources" / "scripts" / "sync_contracts.py"
)
QC_SCRIPTS_DIR = SKILLS_DIR / "quality_check" / "resources" / "scripts"
FLUTTER_SCRIPTS_DIR = SKILLS_DIR / "flutter-quality-check" / "resources" / "scripts"

for _script_dir in (QC_SCRIPTS_DIR, FLUTTER_SCRIPTS_DIR):
    if str(_script_dir) not in sys.path:
        sys.path.insert(0, str(_script_dir))

import validate_flutter_quality as flutter_q  # noqa: E402
import validate_quality_contract as qc_contract  # noqa: E402

LIVE_HASH = "aaaaaaaaaaaaaaaa"
DEAD_HASH = "dddddddddddddddd"


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ws: Any = _load_module("_qpbs_worktree_storage", STORAGE_PATH)
sc: Any = _load_module("_qpbs_sync_contracts", SYNC_SCRIPT)


def _git_env(base_home: Path | None = None, **extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="QPBS Test",
        GIT_AUTHOR_EMAIL="qpbs@example.invalid",
        GIT_COMMITTER_NAME="QPBS Test",
        GIT_COMMITTER_EMAIL="qpbs@example.invalid",
    )
    if base_home is not None:
        env["HOME"] = str(base_home)
        env["REAL_HOME"] = str(base_home)
        env["D3NEXUS_CACHE_ROOT"] = str(base_home / "cache")
    env.update(extra)
    return env


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env or _git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_executable(path: Path, text: str) -> Path:
    _write(path, text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _set_age_days(path: Path, age_days: float) -> None:
    ts = time.time() - age_days * 86400.0
    os.utime(path, (ts, ts))


def _make_rust_repo(root: Path) -> Path:
    repo = root / "rust_repo"
    _write(repo / "Cargo.toml", "[workspace]\n")
    _write(repo / ".gitignore", "/target\n.worktrees/\n")
    _write(repo / "src" / "lib.rs", "pub fn demo() -> i32 { 1 }\n")
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init rust repo")
    return repo


def _make_debug_dir(repo: Path) -> Path:
    debug = repo / "target" / "debug"
    for sub in ("deps", "examples", "build", ".fingerprint", "incremental"):
        (debug / sub).mkdir(parents=True, exist_ok=True)
    (debug / ".cargo-lock").write_text("", encoding="utf-8")
    return debug


def _make_lib_unit(debug: Path, crate: str, hash_hex: str) -> dict[str, Path]:
    deps = debug / "deps"
    paths = {
        "rlib": _write(deps / f"lib{crate}-{hash_hex}.rlib", f"rlib-{hash_hex}" * 64),
        "rmeta": _write(
            deps / f"lib{crate}-{hash_hex}.rmeta", f"rmeta-{hash_hex}" * 64
        ),
        "dep_info": _write(deps / f"{crate}-{hash_hex}.d", "d"),
    }
    fp_dir = debug / ".fingerprint" / f"{crate}-{hash_hex}"
    _write(fp_dir / "invoked.timestamp", "t")
    _write(fp_dir / f"lib-{crate}", "0123456789abcdef")
    _write(fp_dir / f"lib-{crate}.json", "{}")
    paths["fingerprint"] = fp_dir
    return paths


def _artifact_log(*filenames: Path, success: bool = True) -> str:
    lines = [
        json.dumps(
            {
                "reason": "compiler-artifact",
                "fresh": True,
                "filenames": [str(p) for p in filenames],
                "executable": None,
            }
        ),
        json.dumps({"reason": "build-finished", "success": success}),
    ]
    return "\n".join(lines) + "\n"


def _setup_flutter_worktree(
    tmp_path: Path,
    *,
    ensure_bindings_body: str | None = None,
) -> tuple[Path, Path, dict[str, str]]:
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    stub_bin = tmp_path / "stub_flutter_bin"
    _write_executable(stub_bin / "flutter", "#!/usr/bin/env bash\nexit 0\n")
    env = _git_env(
        home,
        D3NEXUS_WARM_BASE="0",
        D3NEXUS_DISK_MIN_GB="0",
        D3NEXUS_DISK_WARN_GB="0",
    )
    env["PATH"] = f"{stub_bin}:{env.get('PATH', '')}"

    repo = tmp_path / "flutter_app"
    _write(
        repo / ".gitignore",
        ".dart_tool/\nsecureFiles/\n.worktrees/\nffi_bindings.marker\n",
    )
    _write(repo / "pubspec.yaml", "name: flutter_app\n")
    _write(repo / "pubspec.lock", "# lock v1\n")
    _write(
        repo / ".vscode" / "settings.json",
        json.dumps({"editor.tabSize": 2}, indent=2) + "\n",
    )
    _write_executable(
        repo
        / ".agents"
        / "skills"
        / "copy_secure_configurations"
        / "resources"
        / "scripts"
        / "copy_secure_files.sh",
        "#!/usr/bin/env sh\necho 'Copied secureFiles cleanly'\n",
    )
    if ensure_bindings_body is not None:
        _write_executable(
            repo / "scripts" / "ensure_bindings_flutter.sh",
            ensure_bindings_body,
        )
    _git(repo, "init", "-q", "-b", "develop", env=env)
    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-q", "-m", "init flutter app", env=env)

    # Seed untracked secureFiles and warm .dart_tool in primary checkout (exercises CoW-seeded branch too)
    _write(repo / "secureFiles" / "env.json", '{"env": "dev"}\n')
    _write(
        repo / ".dart_tool" / "package_config.json",
        json.dumps({"configVersion": 2, "packages": []}) + "\n",
    )

    wt = repo / ".worktrees" / "epic_ffi"
    _git(repo, "worktree", "add", "-q", "-b", "epic/ffi", str(wt), env=env)
    return repo, wt, env


def _setup_satellite_workspace(
    tmp_path: Path,
    rfc_ids: tuple[str, ...],
) -> Path:
    hub_dir = tmp_path / "hub"
    domain = "nexus"
    hub_domain = hub_dir / "shared-contracts" / domain
    _write(
        hub_domain / "api_contract.md",
        f"# API Contract: {domain}\n\n"
        f"- **Domain**: `{domain}`\n"
        "- **Version**: `1.0.0`\n\n"
        "## 2. Authentication and Headers\n"
        "| Header | Type | Required | Description |\n"
        "|---|---|---|---|\n"
        "| Authorization | String | Yes | Bearer token |\n\n"
        "## 3. Endpoints Matrix\n"
        "| Method | Endpoint | Auth | Purpose |\n"
        "|---|---|---|---|\n"
        f"| GET | /api/v1/{domain}/status | Public | Health check |\n\n"
        "## 4. Payload Schemas\n"
        '```json\n{"status": "ok"}\n```\n',
    )
    _write(
        hub_domain / "architecture_and_flow.md",
        f"# Architecture and Flow: {domain}\n\n"
        "## 2. Pipeline Steps\n"
        "1. **Receive**: Accept request.\n",
    )
    rfc_rows = "".join(
        f"| {rfc_id} | Feature {rfc_id} | Hub | Open | 1.1.0 | No |\n"
        for rfc_id in rfc_ids
    )
    _write(
        hub_domain / "gaps_and_rfcs.md",
        f"# Gaps and RFCs Ledger: {domain}\n\n"
        "## 2. Active RFC Ledger\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        f"{rfc_rows}",
    )
    _git(hub_dir, "init", "-q", "-b", "main")
    _git(hub_dir, "add", "-A")
    _git(hub_dir, "commit", "-q", "-m", "init hub contracts")

    sat_dir = tmp_path / "satellite"
    sat_dir.mkdir(parents=True, exist_ok=True)
    _git(sat_dir, "init", "-q", "-b", "main")
    os.symlink(os.path.relpath(hub_domain, sat_dir), sat_dir / "shared-contracts")
    return sat_dir


def _run_sync_inproc(argv: list[str]) -> tuple[int, str, str]:
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with patch("sys.stdout", out_buf), patch("sys.stderr", err_buf):
        rc = sc.main(argv)
    return int(rc), out_buf.getvalue(), err_buf.getvalue()


# ---------------------------------------------------------------------------
# QPBS-HP-03: Rust non-debug profile sweep, Flutter FFI bootstrap & --rfc CLI
# ---------------------------------------------------------------------------


def test_qpbs_hp_03_rust_profiles_ffi_bootstrap_and_multivalue_rfc(
    tmp_path: Path,
) -> None:
    """[QPBS-HP-03] [Tier C - Integration] _worktree_storage sweeps stale non-debug Cargo profiles,
    bootstrap_worktree invokes ensure_bindings_flutter.sh, and sync_contracts accepts multi-value --rfc flags.
    """
    # 1. Stale target/llvm-cov-target (>14 days) vs fresh target/release
    rust_repo = _make_rust_repo(tmp_path)
    target_dir = rust_repo / "target"
    stale_prof = target_dir / "llvm-cov-target"
    stale_fp = _write(
        stale_prof / "debug" / ".fingerprint" / "demo-1" / "stamp", "old" * 256
    )
    stale_lock = _write(stale_prof / "debug" / ".cargo-lock", "")
    _set_age_days(stale_fp, 20.0)
    _set_age_days(stale_lock, 20.0)

    fresh_prof = target_dir / "release"
    fresh_fp = _write(fresh_prof / ".fingerprint" / "demo-2" / "stamp", "new" * 256)
    fresh_lock = _write(fresh_prof / ".cargo-lock", "")
    _set_age_days(fresh_fp, 1.0)
    _set_age_days(fresh_lock, 1.0)

    dry_res = ws.sweep_stale_rust_profiles(
        target_dir, max_age_days=14.0, dry_run=True, list_processes=list
    )
    assert dry_res.status == "dry_run"
    assert dry_res.entries == 1
    assert stale_prof.is_dir()

    sweep_res = ws.sweep_stale_rust_profiles(
        target_dir, max_age_days=14.0, dry_run=False, list_processes=list
    )
    assert sweep_res.status == "swept", sweep_res.detail
    assert sweep_res.entries == 1
    assert not stale_prof.exists()
    assert fresh_prof.is_dir()

    # 2. bootstrap_worktree.sh invokes scripts/ensure_bindings_flutter.sh idempotently (even on CoW-seeded .dart_tool)
    _fl_repo, fl_wt, fl_env = _setup_flutter_worktree(
        tmp_path / "fl_ok",
        ensure_bindings_body=(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "printf 'ready\\n' >> ffi_bindings.marker\n"
        ),
    )
    for expected_lines in (1, 2):
        proc = subprocess.run(
            ["bash", str(BOOTSTRAP_SCRIPT), str(fl_wt)],
            env=fl_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
        if expected_lines == 1:
            assert (
                "Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."
                in proc.stdout
            )
        marker = fl_wt / "ffi_bindings.marker"
        assert marker.is_file()
        assert len(marker.read_text(encoding="utf-8").splitlines()) == expected_lines

    # Also verify failing ensure_bindings_flutter.sh fails loudly and restores IDE title noise
    _fl_bad_repo, fl_bad_wt, fl_bad_env = _setup_flutter_worktree(
        tmp_path / "fl_fail",
        ensure_bindings_body=(
            "#!/usr/bin/env bash\necho 'host rust dylib build failed' >&2\nexit 7\n"
        ),
    )
    _write(
        fl_bad_wt / ".vscode" / "settings.json",
        json.dumps({"editor.tabSize": 2, "window.title": "NOISY_TITLE"}, indent=2)
        + "\n",
    )
    bad_proc = subprocess.run(
        ["bash", str(BOOTSTRAP_SCRIPT), str(fl_bad_wt)],
        env=fl_bad_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_proc.returncode == 7
    assert "host rust dylib build failed" in bad_proc.stderr
    assert json.loads(
        (fl_bad_wt / ".vscode" / "settings.json").read_text(encoding="utf-8")
    ) == {"editor.tabSize": 2}

    # 3. sync_contracts.py accepts multi-value --rfc on ack and check
    sat_dir = _setup_satellite_workspace(tmp_path / "sat_multi", ("RFC-001", "RFC-002"))
    rc_ack, _out_ack, err_ack = _run_sync_inproc(
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--allow-on-base",
            "--rfc",
            "RFC-001",
            "RFC-002",
        ]
    )
    assert rc_ack == 0, err_ack

    rc_chk, out_chk, err_chk = _run_sync_inproc(
        [
            "check",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "RFC-002",
            "--strict",
            "--json",
        ]
    )
    assert rc_chk == 0, f"stdout={out_chk}\nstderr={err_chk}"
    watermark = json.loads(
        (sat_dir / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert sorted(watermark["domains"]["nexus"]["acknowledged_rfcs"]) == [
        "RFC-001",
        "RFC-002",
    ]


# ---------------------------------------------------------------------------
# QPBS-EC-03: maybe_trigger_warm_base age/size/hysteresis & mixed --rfc flags
# ---------------------------------------------------------------------------


def test_qpbs_ec_03_warm_trigger_size_age_hysteresis_and_mixed_rfc_flags(
    tmp_path: Path,
) -> None:
    """[QPBS-EC-03] [Tier C - Integration] maybe_trigger_warm_base triggers on target size
    (with single-fire hysteresis per SHA) or stamp age while preserving fresh for legacy stamps
    without finished_at, and sync_contracts accepts mixed repeated and multi-value --rfc flags.
    """
    repo = _make_rust_repo(tmp_path)
    head_sha = _git(repo, "rev-parse", "HEAD")
    stamp_path = repo / ws.WARM_STAMP_REL
    cache_root = str(tmp_path / "cache")

    def _run_trigger(**extra_env: str) -> tuple[str, list[list[str]]]:
        spawned: list[list[str]] = []
        env = {
            "D3NEXUS_CACHE_ROOT": cache_root,
            "D3NEXUS_WARM_BASE": "1",
            **extra_env,
        }
        status = ws.maybe_trigger_warm_base(
            repo,
            env=env,
            spawn=lambda argv, _cwd, _log: spawned.append(argv),
        )
        return status, spawned

    # Case A: legacy stamp matching HEAD without finished_at and small target/ -> fresh
    _write(stamp_path, json.dumps({"sha": head_sha}))
    status_a, spawns_a = _run_trigger()
    assert status_a == "fresh"
    assert spawns_a == []

    # Case B: stamp finished_at is 10 days old (> default 7.0 days) -> spawned
    _write(
        stamp_path,
        json.dumps({"sha": head_sha, "finished_at": time.time() - 10.0 * 86400.0}),
    )
    status_b, spawns_b = _run_trigger()
    assert status_b == "spawned"
    assert len(spawns_b) == 1

    # Case C: fresh stamp, oversized target/ exceeding D3NEXUS_WARM_TARGET_MAX_GB=0.0001, no size_triggered_sha -> spawned
    _write(
        stamp_path,
        json.dumps({"sha": head_sha, "finished_at": time.time()}),
    )
    blob = repo / "target" / "debug" / "big.bin"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"x" * 200_000)  # ~0.00019 GiB > 0.0001 GiB

    status_c, spawns_c = _run_trigger(D3NEXUS_WARM_TARGET_MAX_GB="0.0001")
    assert status_c == "spawned"
    assert len(spawns_c) == 1

    # Non-positive D3NEXUS_WARM_TARGET_MAX_GB disables size trigger
    status_disabled, spawns_disabled = _run_trigger(D3NEXUS_WARM_TARGET_MAX_GB="0")
    assert status_disabled == "fresh"
    assert spawns_disabled == []

    # Case D: same oversized target/ after stamp records size_triggered_sha == HEAD -> fresh (single-fire hysteresis)
    _write(
        stamp_path,
        json.dumps(
            {
                "sha": head_sha,
                "finished_at": time.time(),
                "target_bytes": 200_000,
                "size_triggered_sha": head_sha,
            }
        ),
    )
    status_d, spawns_d = _run_trigger(D3NEXUS_WARM_TARGET_MAX_GB="0.0001")
    assert status_d == "fresh"
    assert spawns_d == []

    # Verify warm_base itself records target_bytes and size_triggered_sha when post-sweep target/ stays oversized
    warm_res = ws.warm_base(
        repo,
        stack="rust",
        branch="develop",
        steps=((("cargo", "check", "--workspace"), True),),
        env={
            "D3NEXUS_CACHE_ROOT": cache_root,
            "D3NEXUS_WARM_TARGET_MAX_GB": "0.0001",
            "D3NEXUS_WARM_SWEEP": "0",
        },
        runner=lambda _argv, _cwd: 0,
    )
    assert warm_res.status == "warmed"
    written_stamp = ws.read_warm_stamp(repo, "rust")
    assert written_stamp is not None
    assert written_stamp.get("size_triggered_sha") == head_sha
    assert written_stamp.get("target_bytes", 0) >= 200_000
    status_after_warm, spawns_after_warm = _run_trigger(
        D3NEXUS_WARM_TARGET_MAX_GB="0.0001"
    )
    assert status_after_warm == "fresh"
    assert spawns_after_warm == []

    # Mixed multi-value + repeated --rfc flags on ack and check
    sat_dir = _setup_satellite_workspace(
        tmp_path / "sat_mixed", ("RFC-001", "RFC-002", "RFC-003")
    )
    rc_ack, _out_ack, err_ack = _run_sync_inproc(
        [
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--allow-on-base",
            "--rfc",
            "RFC-001",
            "RFC-002",
            "--rfc",
            "RFC-003",
        ]
    )
    assert rc_ack == 0, err_ack
    watermark = json.loads(
        (sat_dir / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert sorted(watermark["domains"]["nexus"]["acknowledged_rfcs"]) == [
        "RFC-001",
        "RFC-002",
        "RFC-003",
    ]
    rc_chk, _out_chk, err_chk = _run_sync_inproc(
        [
            "check",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "RFC-002",
            "--rfc",
            "RFC-003",
            "--strict",
        ]
    )
    assert rc_chk == 0, err_chk


# ---------------------------------------------------------------------------
# QPBS-ST-03: Partial sweep on optional failure, D3NEXUS_WARM_SWEEP=0 & warning
# ---------------------------------------------------------------------------


def test_qpbs_st_03_warm_base_partial_sweep_disable_and_bootstrap_seed_warning(
    tmp_path: Path,
) -> None:
    """[QPBS-ST-03] [Tier C - Integration] warm_base sweeps succeeded step hashes even when an
    optional Cargo step fails, honors D3NEXUS_WARM_SWEEP=0, and surfaces skipped sweep warnings via bootstrap-seed.
    """
    repo = _make_rust_repo(tmp_path)
    debug = _make_debug_dir(repo)
    live = _make_lib_unit(debug, "demo", LIVE_HASH)
    dead = _make_lib_unit(debug, "demo", DEAD_HASH)

    stale_prof = repo / "target" / "llvm-cov-target"
    stale_fp = _write(stale_prof / ".fingerprint" / "cov-1" / "stamp", "old" * 128)
    _set_age_days(stale_fp, 20.0)

    steps = (
        (("cargo", "check", "--workspace"), True),
        (("cargo", "clippy", "--workspace"), False),
    )

    def _capture(argv: tuple[str, ...], _cwd: Path) -> tuple[int, str]:
        if argv[1] == "clippy":
            return 1, _artifact_log(live["rmeta"], success=False)
        return 0, _artifact_log(live["rmeta"], success=True)

    # Run (1): required cargo check succeeds, optional cargo clippy fails -> partial sweep runs and stamps sweep_status == 'swept'
    res1 = ws.warm_base(
        repo,
        stack="rust",
        branch="develop",
        steps=steps,
        env={"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache")},
        capture=_capture,
    )
    assert res1.status == "warmed", res1.detail
    assert res1.sweep is not None
    assert res1.sweep.status == "swept", res1.sweep.detail
    assert live["rlib"].is_file()
    assert not dead["rlib"].exists()
    assert not stale_prof.exists()

    stamp1 = ws.read_warm_stamp(repo, "rust")
    assert stamp1 is not None
    assert stamp1["sweep_status"] == "swept"
    assert "sweep_detail" in stamp1
    assert isinstance(stamp1["target_bytes"], int)
    assert stamp1["optional_failures"] == ["cargo clippy --workspace"]

    # Run (2): D3NEXUS_WARM_SWEEP=0 preserves old target/custom-prof and records sweep_status == 'disabled'
    custom_prof = repo / "target" / "custom-prof"
    custom_fp = _write(custom_prof / ".fingerprint" / "c-1" / "stamp", "old" * 64)
    _set_age_days(custom_fp, 20.0)

    res2 = ws.warm_base(
        repo,
        stack="rust",
        branch="develop",
        steps=((("cargo", "check", "--workspace"), True),),
        env={
            "D3NEXUS_CACHE_ROOT": str(tmp_path / "cache"),
            "D3NEXUS_WARM_SWEEP": "0",
        },
        runner=lambda _argv, _cwd: 0,
    )
    assert res2.status == "warmed"
    assert custom_prof.is_dir()
    stamp2 = ws.read_warm_stamp(repo, "rust")
    assert stamp2 is not None
    assert stamp2["sweep_status"] == "disabled"

    # Run (3): warm stamp recording sweep_status == 'skipped' surfaces WARM_SWEEP_WARNING= via bootstrap-seed
    head_sha = _git(repo, "rev-parse", "HEAD")
    _write(
        repo / ws.WARM_STAMP_REL,
        json.dumps(
            {
                "schema_version": 1,
                "stack": "rust",
                "branch": "develop",
                "sha": head_sha,
                "sweep_status": "skipped",
                "sweep_detail": "Cargo holds the build lock",
            }
        ),
    )
    wt = repo / ".worktrees" / "epic_warn"
    _git(repo, "worktree", "add", "-q", "-b", "epic/warn", str(wt), "HEAD")
    seed_proc = subprocess.run(
        [
            sys.executable,
            str(STORAGE_PATH),
            "bootstrap-seed",
            "--repo-root",
            str(repo),
            "--worktree",
            str(wt),
        ],
        env=_git_env(
            tmp_path / "home_warn",
            D3NEXUS_WARM_BASE="0",
            D3NEXUS_DISK_MIN_GB="0",
            D3NEXUS_DISK_WARN_GB="0",
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert seed_proc.returncode == 0, seed_proc.stderr
    assert (
        "WARM_SWEEP_WARNING=Cargo holds the build lock" in seed_proc.stdout.splitlines()
    )

    # Verify bootstrap_worktree.sh surfaces WARM_SWEEP_WARNING to stderr
    stub_bin = tmp_path / "stub_cargo_bin"
    _write_executable(stub_bin / "cargo", "#!/usr/bin/env bash\nexit 0\n")
    boot_env = _git_env(
        tmp_path / "home_warn",
        D3NEXUS_WARM_BASE="0",
        D3NEXUS_DISK_MIN_GB="0",
        D3NEXUS_DISK_WARN_GB="0",
    )
    boot_env["PATH"] = f"{stub_bin}:{boot_env.get('PATH', '')}"
    boot_proc = subprocess.run(
        ["bash", str(BOOTSTRAP_SCRIPT), str(wt)],
        env=boot_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert boot_proc.returncode == 0, boot_proc.stderr
    assert "Cargo holds the build lock" in boot_proc.stderr


# ---------------------------------------------------------------------------
# QPBS-AR-03: sweep_stale_rust_profiles safety guards
# ---------------------------------------------------------------------------


def test_qpbs_ar_03_sweep_stale_rust_profiles_safety_guards(
    tmp_path: Path,
) -> None:
    """[QPBS-AR-03] [Tier C - Integration] sweep_stale_rust_profiles respects symlinks,
    nested .cargo-lock holders, criterion baselines, and running Rust processes without touching target/debug.
    """
    target_dir = tmp_path / "target"

    # 1. target/debug (old mtime) -> NEVER touched
    debug_fp = _write(target_dir / "debug" / ".fingerprint" / "d-1" / "stamp", "dbg")
    debug_lock = _write(target_dir / "debug" / ".cargo-lock", "")
    _set_age_days(debug_fp, 30.0)
    _set_age_days(debug_lock, 30.0)

    # 2. Symlinked target/release pointing outside -> neither symlink nor external target touched
    external_release = tmp_path / "external_release"
    ext_fp = _write(external_release / ".fingerprint" / "r-1" / "stamp", "ext")
    _set_age_days(ext_fp, 30.0)
    os.symlink(external_release, target_dir / "release")

    # 3. Nested locked target/aarch64-apple-darwin/debug/.cargo-lock (old mtime) -> untouched while locked
    triple_dir = target_dir / "aarch64-apple-darwin"
    triple_fp = _write(triple_dir / "debug" / ".fingerprint" / "t-1" / "stamp", "tri")
    triple_lock = _write(triple_dir / "debug" / ".cargo-lock", "")
    _set_age_days(triple_fp, 30.0)
    _set_age_days(triple_lock, 30.0)

    # 4. target/criterion baseline dir (old mtime) -> untouched
    crit_file = _write(target_dir / "criterion" / "bench_a" / "base.json", "{}")
    _set_age_days(crit_file, 30.0)

    # 5. Non-profile directory target/doc (no .cargo-lock or .fingerprint) -> untouched
    doc_file = _write(target_dir / "doc" / "index.html", "<html></html>")
    _set_age_days(doc_file, 30.0)

    # 6. Unlocked stale target/custom-prof containing .fingerprint aged 20 days -> REMOVED
    custom_prof = target_dir / "custom-prof"
    custom_fp_dir = custom_prof / ".fingerprint"
    custom_fp_dir.mkdir(parents=True)
    _set_age_days(custom_fp_dir, 20.0)
    _set_age_days(custom_prof, 20.0)

    # Running Rust tool referencing target_dir skips entire sweep without removing custom-prof
    running_res = ws.sweep_stale_rust_profiles(
        target_dir,
        max_age_days=14.0,
        list_processes=lambda: [
            f"/toolchain/bin/rustc --crate-name demo --out-dir {target_dir}/debug/deps"
        ],
    )
    assert running_res.status == "skipped"
    assert running_res.entries == 0
    assert custom_prof.is_dir()

    # Hold exclusive flock on nested target/aarch64-apple-darwin/debug/.cargo-lock
    with triple_lock.open("r+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = ws.sweep_stale_rust_profiles(
            target_dir,
            max_age_days=14.0,
            list_processes=list,
        )

    assert result.status == "swept", result.detail
    assert result.entries == 1
    assert not custom_prof.exists()
    assert (target_dir / "debug").is_dir() and debug_fp.is_file()
    assert (target_dir / "release").is_symlink()
    assert external_release.is_dir() and ext_fp.is_file()
    assert triple_dir.is_dir() and triple_fp.is_file()
    assert (target_dir / "criterion").is_dir() and crit_file.is_file()
    assert (target_dir / "doc").is_dir() and doc_file.is_file()


# ---------------------------------------------------------------------------
# QPBS-FR-03: validate_flutter_quality FFI bindings preflight fails closed
# ---------------------------------------------------------------------------


def test_qpbs_fr_03_flutter_quality_ffi_bindings_preflight_blocks_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[QPBS-FR-03] [Tier C - Integration] validate_flutter_quality run_capabilities fails closed
    with BLOCKED when scripts/ensure_bindings_flutter.sh exits non-zero.
    """
    repo = tmp_path / "flutter_ffi_repo"
    _write(repo / ".gitignore", "build/\n*.marker\n")
    _write(repo / "pubspec.yaml", "name: flutter_ffi_repo\n")
    _write_executable(
        repo / "scripts" / "ensure_bindings_flutter.sh",
        "#!/usr/bin/env bash\n"
        "echo 'missing host rust dylib: libcore.dylib' >&2\n"
        "exit 1\n",
    )
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init flutter ffi repo")
    sha = _git(repo, "rev-parse", "HEAD")

    isolated_tmp = tmp_path / "isolated_tmp"
    isolated_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(isolated_tmp))

    test_marker = repo / "test_executed.marker"
    test_cmd = [
        sys.executable,
        "-c",
        f"from pathlib import Path; Path({str(test_marker)!r}).write_text('ran\\n', encoding='utf-8')",
    ]
    config: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "format": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "boundaries": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "test": test_cmd,
            "coverage": {
                "command": [sys.executable, "-c", "import sys; sys.exit(0)"],
                "threshold": 0.8,
            },
        },
        "profiles": {
            "pr": ["format", "test"],
            "epic": ["boundaries", "test", "coverage"],
        },
    }

    res = flutter_q.run_capabilities(
        config=config,
        profile="pr",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
    )
    assert res["status"] == "BLOCKED", res
    assert any(
        b.get("code") == "ffi_bindings_preflight_failed"
        and "missing host rust dylib" in str(b.get("message", ""))
        for b in res["blockers"]
    ), res["blockers"]
    assert not test_marker.exists(), (
        "Test capability must not execute when FFI preflight fails"
    )
    contract_res = qc_contract.validate_provider_result(
        res,
        {
            "contract_version": 1,
            "profile": "pr",
            "repository_sha": sha,
            "provider_id": "flutter-core",
            "base_ref": "main",
        },
    )
    assert contract_res["status"] == "PASS", contract_res

    # run_preflight() also surfaces ffi_bindings_preflight_failed cleanly (absolute & relative repo_root)
    pre = flutter_q.run_preflight(repo, min_free_gb=0.0, sweep_profraw=False)
    assert pre["status"] == "BLOCKED"
    assert any(
        f.get("code") == "ffi_bindings_preflight_failed" for f in pre["findings"]
    )
    with monkeypatch.context() as mp:
        mp.chdir(tmp_path)
        rel_pre = flutter_q.run_preflight(
            Path(repo.name), min_free_gb=0.0, sweep_profraw=False
        )
    assert rel_pre["status"] == "BLOCKED", rel_pre
    assert any(
        f.get("code") == "ffi_bindings_preflight_failed"
        and "missing host rust dylib" in str(f.get("message", ""))
        for f in rel_pre["findings"]
    ), rel_pre["findings"]

    # When ensure_bindings_flutter.sh succeeds, run_capabilities invokes it ONCE before test/coverage
    preflight_counter = repo / "ffi_preflight_calls.marker"
    _write_executable(
        repo / "scripts" / "ensure_bindings_flutter.sh",
        "#!/usr/bin/env bash\n"
        f"printf 'called\\n' >> {str(preflight_counter)!r}\n"
        "exit 0\n",
    )
    _git(repo, "add", "scripts/ensure_bindings_flutter.sh")
    _git(repo, "commit", "-q", "-m", "fix ffi preflight")
    sha2 = _git(repo, "rev-parse", "HEAD")

    res_ok = flutter_q.run_capabilities(
        config=config,
        profile="epic",
        repository_sha=sha2,
        repo_root=repo,
        provider_id="flutter-core",
    )
    assert res_ok["status"] == "PASS", res_ok
    assert test_marker.is_file()
    assert preflight_counter.read_text(encoding="utf-8").splitlines() == ["called"]

    # Relative repo_root works for _run_ffi_bindings_preflight(), run_preflight(), and CLI --preflight --repo-root
    with monkeypatch.context() as mp:
        mp.chdir(tmp_path)
        assert flutter_q._run_ffi_bindings_preflight(Path(repo.name)) is None
        rel_pre_ok = flutter_q.run_preflight(
            Path(repo.name), min_free_gb=0.0, sweep_profraw=False
        )
    assert rel_pre_ok["status"] == "PASS", rel_pre_ok

    manifest_path = _write(
        repo / ".agents" / "quality" / "flutter-quality.json",
        json.dumps(config, indent=2) + "\n",
    )
    cli_rel = subprocess.run(
        [
            sys.executable,
            str(FLUTTER_SCRIPTS_DIR / "validate_flutter_quality.py"),
            str(manifest_path.relative_to(tmp_path)),
            "--profile",
            "pr",
            "--preflight",
            "--repo-root",
            repo.name,
            "--json",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    parsed_cli_rel = json.loads(cli_rel.stdout)
    assert not any(
        f.get("code") == "ffi_bindings_preflight_failed"
        for f in parsed_cli_rel["findings"]
    ), parsed_cli_rel
    assert preflight_counter.read_text(encoding="utf-8").splitlines() == [
        "called",
        "called",
        "called",
        "called",
    ]

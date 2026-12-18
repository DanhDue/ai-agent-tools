"""Integration tests for capability cache required_outputs, peek, base_ref schema, and kit provenance.

Covers BDD Scenarios:
- QGCCH-HP-01: Linked-worktree capability cache lookup misses with required_output_missing when
  unstored build outputs are absent and hits once materialized without escaping tmp_path
- QGCCH-HP-02: Read-only _capability_cache.peek reports would_hit, required_output_missing,
  and key_commands_unprobed without copying artifacts or spawning key_commands
- QGCCH-EC-01: Empty leftover required_outputs directory or broken symlink triggers
  required_output_missing on both lookup and store
- QGCCH-AR-01: All 6 stack quality schemas and check-quality.schema.json validate
  required_outputs and optional base_ref while rejecting unsafe paths
- QGCCH-FR-01: Contract validation errors surface installed d3nexus kit version and
  schema path provenance
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
QC_SCRIPTS = SKILLS_DIR / "quality_check" / "resources" / "scripts"
QC_SCHEMAS = SKILLS_DIR / "quality_check" / "resources" / "schemas"
CONTRACT_SCRIPT = QC_SCRIPTS / "validate_quality_contract.py"
ALL_STACKS = ("android", "flutter", "ios", "python", "rust", "web")
TRANSIENT_STATE_FILES = frozenset({"quality_active.json", ".quality_active.lock"})


def _load_qc_module(name: str) -> Any:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module(name)


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["D3NEXUS_HOST_LOAD_MAX"] = "0"
    env["D3NEXUS_HOST_MEMORY_GATE"] = "0"
    return env


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _init_repo_with_worktree(
    tmp_path: Path, worktree_names: Sequence[str] = ("wt_b",)
) -> tuple[Path, dict[str, Path], str]:
    wt_a = tmp_path / "wt_a"
    wt_a.mkdir(parents=True)
    _git(wt_a, "init", "-q", "-b", "main")
    (wt_a / "src").mkdir()
    (wt_a / "src" / "lib.rs").write_text(
        "pub fn answer() -> u32 { 42 }\n", encoding="utf-8"
    )
    (wt_a / ".gitignore").write_text(
        "build/\ntarget/\npkg/\ndist/\nran_key_cmd\n", encoding="utf-8"
    )
    _git(wt_a, "add", "-A")
    _git(wt_a, "commit", "-q", "-m", "Initial fixture")
    head_sha = _git(wt_a, "rev-parse", "HEAD")

    worktrees: dict[str, Path] = {}
    for name in worktree_names:
        wt_path = tmp_path / name
        _git(wt_a, "worktree", "add", "--detach", str(wt_path), "HEAD")
        worktrees[name] = wt_path
    return wt_a, worktrees, head_sha


def _is_transient_state_file(name: str) -> bool:
    return (
        name in TRANSIENT_STATE_FILES
        or name.endswith((".lock", ".tmp"))
        or name.startswith(".tmp-")
    )


def _snapshot_state_dir(state_dir: Path) -> dict[str, bytes]:
    if not state_dir.is_dir():
        return {}
    snapshot: dict[str, bytes] = {}
    for path in sorted(state_dir.rglob("*")):
        if not path.is_file() or _is_transient_state_file(path.name):
            continue
        try:
            rel = path.relative_to(state_dir).as_posix()
            snapshot[rel] = path.read_bytes()
        except FileNotFoundError:
            continue
    return snapshot


def _minimal_stack_manifest(
    stack: str, cache_entry: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    if stack == "web":
        manifest: dict[str, Any] = {
            "schema_version": 1,
            "capabilities": {
                "type_check": ["npm", "run", "typecheck"],
                "lint": ["npm", "run", "lint"],
                "test_unit": ["npm", "run", "test:unit"],
                "test_e2e": ["npm", "run", "test:e2e"],
                "build": ["npm", "run", "build"],
                "coverage": {"command": ["npm", "run", "coverage"], "threshold": 0.8},
            },
            "profiles": {
                "pr": ["type_check", "lint", "test_unit", "build"],
                "epic": ["type_check", "lint", "test_unit", "test_e2e", "build"],
            },
        }
    else:
        manifest = {
            "schema_version": 1,
            "capabilities": {
                "lint": ["echo", "lint"],
                "architecture": ["echo", "arch"],
                "boundaries": ["echo", "boundaries"],
                "test": ["echo", "test"],
                "build": ["echo", "build"],
                "coverage": {"command": ["echo", "cov"], "threshold": 0.8},
            },
            "profiles": {
                "pr": ["lint", "test", "build"],
                "epic": [
                    "lint",
                    "architecture",
                    "boundaries",
                    "test",
                    "build",
                    "coverage",
                ],
            },
        }
    if cache_entry is not None:
        manifest["capability_cache"] = {"build": dict(cache_entry)}
    return manifest


def _run_cli(script: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=REPO_ROOT,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def test_qgcch_hp_01_linked_worktree_required_outputs_and_live_store_sentinel(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-01] Linked-worktree lookup misses with required_output_missing without partial writes and hits once materialized."""
    cache_mod = _load_qc_module("_capability_cache")
    live_state_dir = REPO_ROOT / ".devtool" / "state"
    before_state = _snapshot_state_dir(live_state_dir)

    wt_a, worktrees, head_sha = _init_repo_with_worktree(tmp_path, ("wt_b",))
    wt_b = worktrees["wt_b"]
    entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/report.json"],
        "required_outputs": ["target/bindings.wasm", "pkg"],
    }
    cmd = ["cargo", "build", "--target", "wasm32-unknown-unknown"]

    payload = b'{"ok": true, "lines": 42}\n'
    (wt_a / "build").mkdir(parents=True)
    (wt_a / "build" / "report.json").write_bytes(payload)
    (wt_a / "target").mkdir(parents=True)
    (wt_a / "target" / "bindings.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
    (wt_a / "pkg").mkdir(parents=True)
    (wt_a / "pkg" / "index.js").write_text(
        "export const ok = true;\n", encoding="utf-8"
    )

    stored = cache_mod.store(
        wt_a,
        "rust-core",
        "wasm",
        entry,
        cmd,
        "main",
        1.5,
        uses_base_ref=False,
    )
    assert stored == {"stored": True, "reason": "stored"}

    first_lookup = cache_mod.lookup(
        wt_b,
        "rust-core",
        "wasm",
        entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert first_lookup == {
        "hit": False,
        "reason": "required_output_missing",
        "head_sha": "",
        "duration": 0.0,
    }
    assert not (wt_b / "build" / "report.json").exists()

    (wt_b / "target").mkdir(parents=True)
    (wt_b / "target" / "bindings.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
    (wt_b / "pkg").mkdir(parents=True)
    (wt_b / "pkg" / "index.js").write_text(
        "export const ok = true;\n", encoding="utf-8"
    )

    second_lookup = cache_mod.lookup(
        wt_b,
        "rust-core",
        "wasm",
        entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert second_lookup == {
        "hit": True,
        "reason": "hit",
        "head_sha": head_sha,
        "duration": 1.5,
    }
    assert (wt_b / "build" / "report.json").read_bytes() == payload

    # Overlapping artifact + required_output restores cleanly in a fresh worktree.
    overlap_entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/report.json"],
        "required_outputs": ["build/report.json"],
    }
    assert cache_mod.store(
        wt_a,
        "rust-core",
        "overlap",
        overlap_entry,
        cmd,
        "main",
        0.75,
        uses_base_ref=False,
    ) == {"stored": True, "reason": "stored"}
    (wt_b / "build" / "report.json").unlink()
    overlap_hit = cache_mod.lookup(
        wt_b,
        "rust-core",
        "overlap",
        overlap_entry,
        cmd,
        "main",
        "pr",
        uses_base_ref=False,
    )
    assert overlap_hit["hit"] is True
    assert (wt_b / "build" / "report.json").read_bytes() == payload

    after_state = _snapshot_state_dir(live_state_dir)
    assert after_state == before_state


def test_qgcch_hp_02_read_only_peek_reports_hit_missing_and_key_commands_unprobed(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-02] Read-only peek reports would_hit, required_output_missing, and key_commands_unprobed without side effects."""
    cache_mod = _load_qc_module("_capability_cache")
    wt_a, worktrees, head_sha = _init_repo_with_worktree(
        tmp_path, ("wt_ready", "wt_cold")
    )
    wt_ready = worktrees["wt_ready"]
    wt_cold = worktrees["wt_cold"]

    entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/out.txt"],
        "required_outputs": ["dist/app.wasm"],
    }
    cmd = ["tool", "build"]
    (wt_a / "build").mkdir(parents=True)
    (wt_a / "build" / "out.txt").write_text("artifact-v1\n", encoding="utf-8")
    (wt_a / "dist").mkdir(parents=True)
    (wt_a / "dist" / "app.wasm").write_bytes(b"\x00asm")
    assert cache_mod.store(
        wt_a,
        "rust-core",
        "build",
        entry,
        cmd,
        "main",
        2.25,
        uses_base_ref=False,
    ) == {"stored": True, "reason": "stored"}

    (wt_ready / "dist").mkdir(parents=True)
    (wt_ready / "dist" / "app.wasm").write_bytes(b"\x00asm")

    ready_peek = cache_mod.peek(
        wt_ready,
        "rust-core",
        "build",
        entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert ready_peek == {
        "would_hit": True,
        "reason": "hit",
        "head_sha": head_sha,
        "duration": 2.25,
    }
    assert not (wt_ready / "build" / "out.txt").exists()

    cold_peek = cache_mod.peek(
        wt_cold,
        "rust-core",
        "build",
        entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert cold_peek == {
        "would_hit": False,
        "reason": "required_output_missing",
        "head_sha": "",
        "duration": 0.0,
    }
    assert not (wt_cold / "build" / "out.txt").exists()

    # Key-commands entry: warmed from wt_a, probed read-only on wt_ready and wt_cold.
    kc_entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/out.txt"],
        "required_outputs": ["dist/app.wasm"],
        "key_commands": [[sys.executable, "-c", 'open("ran_key_cmd", "w").write("1")']],
    }
    assert cache_mod.store(
        wt_a,
        "rust-core",
        "kc_build",
        kc_entry,
        cmd,
        "main",
        3.5,
        uses_base_ref=False,
    ) == {"stored": True, "reason": "stored"}
    assert not (wt_ready / "ran_key_cmd").exists()

    kc_ready_peek = cache_mod.peek(
        wt_ready,
        "rust-core",
        "kc_build",
        kc_entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert kc_ready_peek == {
        "would_hit": None,
        "reason": "key_commands_unprobed",
        "head_sha": head_sha,
        "duration": 3.5,
    }
    assert not (wt_ready / "ran_key_cmd").exists()
    assert not (wt_ready / "build" / "out.txt").exists()

    # Deterministic misses short-circuit before key_commands_unprobed without spawning key_commands.
    kc_cold_peek = cache_mod.peek(
        wt_cold,
        "rust-core",
        "kc_build",
        kc_entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert kc_cold_peek["would_hit"] is False
    assert kc_cold_peek["reason"] == "required_output_missing"
    assert not (wt_cold / "ran_key_cmd").exists()

    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "kc_build",
            kc_entry,
            cmd,
            "main",
            "release",
            uses_base_ref=False,
        )["reason"]
        == "profile_bypass"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "kc_build",
            kc_entry,
            ["other", "cmd"],
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "key_mismatch"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            entry,
            ["other", "cmd"],
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "key_mismatch"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            {**entry, "required_outputs": ["../escape"]},
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "unsafe_artifact_path"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            {**entry, "closure": ["missing.rs"]},
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "key_unavailable"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "never_stored",
            entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "no_record"
    )

    non_git = tmp_path / "non_git"
    non_git.mkdir()
    assert (
        cache_mod.peek(
            non_git,
            "rust-core",
            "build",
            entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "no_git"
    )

    # Dirty closure returns dirty_closure without running key_commands.
    (wt_ready / "src" / "lib.rs").write_text(
        "pub fn answer() -> u32 { 7 }\n", encoding="utf-8"
    )
    dirty_peek = cache_mod.peek(
        wt_ready,
        "rust-core",
        "kc_build",
        kc_entry,
        cmd,
        "main",
        "epic",
        uses_base_ref=False,
    )
    assert dirty_peek == {
        "would_hit": False,
        "reason": "dirty_closure",
        "head_sha": "",
        "duration": 0.0,
    }
    assert not (wt_ready / "ran_key_cmd").exists()

    # Fresh repo without cache dir returns no_record without creating cache dir.
    fresh_repo = tmp_path / "fresh_repo"
    fresh_repo.mkdir()
    _git(fresh_repo, "init", "-q", "-b", "main")
    (fresh_repo / "src").mkdir()
    (fresh_repo / "src" / "lib.rs").write_text("pub fn x() {}\n", encoding="utf-8")
    _git(fresh_repo, "add", "-A")
    _git(fresh_repo, "commit", "-q", "-m", "init")
    assert (
        cache_mod.peek(
            fresh_repo,
            "rust-core",
            "build",
            entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "no_record"
    )
    assert not cache_mod.cache_root(fresh_repo).exists()

    # Corrupt cache record and missing stored artifact are caught cleanly by peek.
    _git(wt_ready, "checkout", "--", "src/lib.rs")
    cache_dir = cache_mod.cache_root(wt_ready)
    rec_path = cache_dir / "rust-core__build.json"
    rec_data = json.loads(rec_path.read_text(encoding="utf-8"))
    stored_file = (
        cache_dir
        / "artifacts"
        / "rust-core__build"
        / rec_data["generation"]
        / "build/out.txt"
    )
    stored_file.unlink()
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "artifact_missing"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            {**entry, "artifacts": ["build/other.txt"]},
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "artifact_missing"
    )
    rec_path.write_text("{corrupt json", encoding="utf-8")
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "corrupt_record"
    )
    assert (
        cache_mod.peek(
            wt_ready,
            "rust-core",
            "build",
            entry,
            cmd,
            "no-such-ref",
            "epic",
            uses_base_ref=True,
        )["reason"]
        == "key_unavailable"
    )


def test_required_outputs_left_by_another_build_miss_the_cache(tmp_path: Path) -> None:
    """A PASS is reused only where the required outputs hold the bytes it was earned with."""
    cache_mod = _load_qc_module("_capability_cache")
    wt_a, worktrees, _head = _init_repo_with_worktree(tmp_path, ("wt_b",))
    wt_b = worktrees["wt_b"]
    entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/report.json"],
        "required_outputs": ["target/out.wasm", "pkg"],
    }
    run = ("rust-core", "wasm", entry, ["cargo", "wasm"], "main")
    for tree in (wt_a, wt_b):
        for rel, text in (("target/out.wasm", "new"), ("pkg/sub/index.js", "new")):
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_text(text, encoding="utf-8")
    (wt_a / "build").mkdir()
    (wt_a / "build" / "report.json").write_text("{}\n", encoding="utf-8")
    assert cache_mod.store(wt_a, *run, 1.0, uses_base_ref=False)["stored"] is True

    def reasons() -> tuple[str, str]:
        peeked = cache_mod.peek(wt_b, *run, "epic", uses_base_ref=False)
        served = cache_mod.lookup(wt_b, *run, "epic", uses_base_ref=False)
        assert served["hit"] is (peeked["would_hit"] is True)
        return peeked["reason"], served["reason"]

    changed = ("required_output_changed", "required_output_changed")
    (wt_b / "target" / "out.wasm").write_text("old", encoding="utf-8")
    assert reasons() == changed
    (wt_b / "target" / "out.wasm").write_text("new", encoding="utf-8")

    (wt_b / "pkg" / "sub" / "index.js").write_text("old", encoding="utf-8")
    assert reasons() == changed
    (wt_b / "pkg" / "sub" / "index.js").write_text("new", encoding="utf-8")

    leftover = wt_b / "pkg" / "removed_module.js"
    leftover.write_text("old", encoding="utf-8")
    assert reasons() == changed
    assert not (wt_b / "build" / "report.json").exists()
    leftover.unlink()

    assert reasons() == ("hit", "hit")

    record_path = cache_mod.cache_root(wt_a) / "rust-core__wasm.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    del record["required_outputs"]
    record_path.write_text(json.dumps(record), encoding="utf-8")
    assert reasons() == changed


@pytest.mark.parametrize("kind", ["unreadable", "linked", "pipe"])
def test_output_folder_that_cannot_be_read_in_full_is_never_trusted(
    tmp_path: Path, kind: str
) -> None:
    """Content the digest cannot cover blocks both storing a PASS and reusing one."""
    cache_mod = _load_qc_module("_capability_cache")
    wt_a, worktrees, _head = _init_repo_with_worktree(tmp_path, ("wt_b",))
    wt_b = worktrees["wt_b"]
    entry: dict[str, Any] = {"closure": ["src/lib.rs"], "required_outputs": ["pkg"]}
    run = ("rust-core", "wasm", entry, ["cargo", "wasm"], "main")
    for tree in (wt_a, wt_b):
        (tree / "pkg").mkdir()
        (tree / "pkg" / "index.js").write_text("new", encoding="utf-8")
    assert cache_mod.store(wt_a, *run, 1.0, uses_base_ref=False)["stored"] is True
    assert cache_mod.lookup(wt_b, *run, "epic", uses_base_ref=False)["hit"] is True

    hidden = wt_b / "pkg" / "sub"
    if kind == "linked":
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        hidden.symlink_to(elsewhere, target_is_directory=True)
    elif kind == "pipe":
        os.mkfifo(hidden)
    else:
        hidden.mkdir()
        (hidden / "old.js").write_text("old", encoding="utf-8")
        hidden.chmod(0)
        if os.access(hidden, os.R_OK):
            pytest.skip("this user can read every folder")
    try:
        served = cache_mod.lookup(wt_b, *run, "epic", uses_base_ref=False)
        peeked = cache_mod.peek(wt_b, *run, "epic", uses_base_ref=False)
        stored = cache_mod.store(wt_b, *run, 1.0, uses_base_ref=False)
    finally:
        if kind == "unreadable":
            hidden.chmod(0o700)

    assert (served["hit"], served["reason"]) == (False, "required_output_changed")
    assert (peeked["would_hit"], peeked["reason"]) == (False, "required_output_changed")
    assert stored == {"stored": False, "reason": "required_output_unreadable"}


def test_qgcch_ec_01_empty_dir_and_dangling_symlink_fail_required_outputs_on_store_and_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[QGCCH-EC-01] Empty leftover required_outputs directory or dangling symlink triggers required_output_missing on store and lookup."""
    cache_mod = _load_qc_module("_capability_cache")
    wt_a, worktrees, _ = _init_repo_with_worktree(tmp_path, ("wt_b",))
    wt_b = worktrees["wt_b"]

    entry: dict[str, Any] = {
        "closure": ["src/lib.rs"],
        "artifacts": ["build/report.json"],
        "required_outputs": ["pkg", "target/out.wasm"],
    }
    cmd = ["cargo", "wasm"]

    (wt_a / "build").mkdir(parents=True)
    (wt_a / "build" / "report.json").write_text('{"status": "ok"}\n', encoding="utf-8")
    (wt_a / "target").mkdir(parents=True)
    (wt_a / "target" / "out.wasm").write_bytes(b"\x00asm")
    (wt_a / "pkg").mkdir(parents=True)  # Empty directory!

    empty_dir_store = cache_mod.store(
        wt_a, "rust-core", "wasm", entry, cmd, "main", 1.0, uses_base_ref=False
    )
    assert empty_dir_store == {"stored": False, "reason": "required_output_missing"}

    # Populate pkg/, replace target/out.wasm with dangling symlink.
    (wt_a / "pkg" / "index.js").write_text("export {};\n", encoding="utf-8")
    (wt_a / "target" / "out.wasm").unlink()
    (wt_a / "target" / "out.wasm").symlink_to("missing_target.wasm")

    dangling_store = cache_mod.store(
        wt_a, "rust-core", "wasm", entry, cmd, "main", 1.0, uses_base_ref=False
    )
    assert dangling_store == {"stored": False, "reason": "required_output_missing"}

    # Materialize valid outputs and store cleanly.
    (wt_a / "target" / "out.wasm").unlink()
    (wt_a / "target" / "out.wasm").write_bytes(b"\x00asm")
    assert cache_mod.store(
        wt_a, "rust-core", "wasm", entry, cmd, "main", 1.0, uses_base_ref=False
    ) == {"stored": True, "reason": "stored"}

    # Lookup in wt_b with empty pkg/ fails with required_output_missing and zero writes.
    (wt_b / "target").mkdir(parents=True)
    (wt_b / "target" / "out.wasm").write_bytes(b"\x00asm")
    (wt_b / "pkg").mkdir(parents=True)
    empty_dir_lookup = cache_mod.lookup(
        wt_b, "rust-core", "wasm", entry, cmd, "main", "epic", uses_base_ref=False
    )
    assert empty_dir_lookup == {
        "hit": False,
        "reason": "required_output_missing",
        "head_sha": "",
        "duration": 0.0,
    }
    assert not (wt_b / "build" / "report.json").exists()

    # Populate pkg/, make target/out.wasm a dangling symlink -> still required_output_missing.
    (wt_b / "pkg" / "index.js").write_text("export {};\n", encoding="utf-8")
    (wt_b / "target" / "out.wasm").unlink()
    (wt_b / "target" / "out.wasm").symlink_to("missing_target.wasm")
    dangling_lookup = cache_mod.lookup(
        wt_b, "rust-core", "wasm", entry, cmd, "main", "epic", uses_base_ref=False
    )
    assert dangling_lookup == {
        "hit": False,
        "reason": "required_output_missing",
        "head_sha": "",
        "duration": 0.0,
    }
    assert not (wt_b / "build" / "report.json").exists()

    # Unsafe required_outputs path fails closed in _prepare for both lookup and store.
    unsafe_entry = {**entry, "required_outputs": ["../outside"]}
    assert (
        cache_mod.lookup(
            wt_b,
            "rust-core",
            "wasm",
            unsafe_entry,
            cmd,
            "main",
            "epic",
            uses_base_ref=False,
        )["reason"]
        == "unsafe_artifact_path"
    )
    assert (
        cache_mod.store(
            wt_a,
            "rust-core",
            "wasm",
            unsafe_entry,
            cmd,
            "main",
            1.0,
            uses_base_ref=False,
        )["reason"]
        == "unsafe_artifact_path"
    )

    # _output_exists handles OSError during iterdir safely.
    orig_iterdir = Path.iterdir

    def _raise_oserror(self: Path) -> Any:
        if self.name == "pkg":
            raise PermissionError("unreadable")
        return orig_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", _raise_oserror)
    assert cache_mod._output_exists(wt_a, "pkg") is False


def test_qgcch_ar_01_all_six_schemas_validators_and_registry_base_ref(
    tmp_path: Path,
) -> None:
    """[QGCCH-AR-01] All 6 stack schemas/validators accept required_outputs and check_quality validates base_ref while rejecting unsafe inputs."""
    contract_mod = _load_qc_module("validate_quality_contract")

    check_schema = json.loads(
        (QC_SCHEMAS / "check-quality.schema.json").read_text(encoding="utf-8")
    )
    assert check_schema["properties"]["base_ref"] == {
        "type": "string",
        "minLength": 1,
        "pattern": "^[^\\s]+$",
    }

    for stack in ALL_STACKS:
        schema_path = (
            SKILLS_DIR
            / f"{stack}-quality-check"
            / "resources"
            / "schemas"
            / f"{stack}-quality.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        entry_props = schema["properties"]["capability_cache"]["additionalProperties"][
            "properties"
        ]
        assert entry_props["required_outputs"] == {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
        }

        validator_script = (
            SKILLS_DIR
            / f"{stack}-quality-check"
            / "resources"
            / "scripts"
            / f"validate_{stack}_quality.py"
        )

        valid_file = tmp_path / f"{stack}_valid.json"
        valid_manifest = _minimal_stack_manifest(
            stack,
            {
                "closure": ["src"],
                "required_outputs": ["dist/app.wasm", "pkg"],
            },
        )
        valid_file.write_text(json.dumps(valid_manifest), encoding="utf-8")
        proc_ok = _run_cli(
            validator_script, [str(valid_file), "--profile", "pr", "--json"]
        )
        assert proc_ok.returncode == 0, f"{stack}: {proc_ok.stdout} {proc_ok.stderr}"
        parsed_ok = json.loads(proc_ok.stdout)
        assert parsed_ok["status"] == "PASS"

        for bad_idx, bad_outputs in enumerate(
            (
                ["../outside"],
                ["pkg/*.wasm"],
                ["pkg/a?.wasm"],
                ["pkg/[ab].wasm"],
                [":(glob)pkg/**"],
                "pkg",
                [""],
            )
        ):
            bad_file = tmp_path / f"{stack}_bad_{bad_idx}.json"
            bad_manifest = _minimal_stack_manifest(
                stack,
                {
                    "closure": ["src"],
                    "required_outputs": bad_outputs,
                },
            )
            bad_file.write_text(json.dumps(bad_manifest), encoding="utf-8")
            proc_bad = _run_cli(
                validator_script, [str(bad_file), "--profile", "pr", "--json"]
            )
            assert proc_bad.returncode == 1, f"{stack} bad={bad_outputs}"
            parsed_bad = json.loads(proc_bad.stdout)
            assert parsed_bad["status"] == "BLOCKED"
            assert any(
                f["code"] == "invalid_capability_cache" for f in parsed_bad["findings"]
            ), parsed_bad

    valid_registry = {
        "schema_version": 1,
        "base_ref": "develop",
        "providers": [
            {
                "id": "python-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    ok_reg = contract_mod.validate_registry(
        valid_registry, "pr", available_skills={"d3nexus:python-quality-check"}
    )
    assert ok_reg["status"] == "PASS"
    assert ok_reg["findings"] == []

    for bad_ref in ("bad ref", "", "   ", "develop\n", 123, True):
        bad_registry = {**valid_registry, "base_ref": bad_ref}
        bad_reg = contract_mod.validate_registry(
            bad_registry, "pr", available_skills={"d3nexus:python-quality-check"}
        )
        assert bad_reg["status"] == "BLOCKED", bad_ref
        assert any(
            f["code"] == "invalid_base_ref" and f.get("field") == "base_ref"
            for f in bad_reg["findings"]
        ), (bad_ref, bad_reg)


def test_qgcch_fr_01_contract_validation_errors_surface_kit_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[QGCCH-FR-01] Contract validation errors surface installed d3nexus kit version and schema path provenance in JSON and text CLI modes."""
    common_mod = _load_qc_module("_provider_manifest_common")
    plugin = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
    expected_name = plugin["name"]
    expected_version = plugin["version"]
    assert expected_name == "d3nexus"

    py_validator = (
        SKILLS_DIR
        / "python-quality-check"
        / "resources"
        / "scripts"
        / "validate_python_quality.py"
    )
    py_schema_rel = (
        "skills/python-quality-check/resources/schemas/python-quality.schema.json"
    )
    reg_schema_rel = "skills/quality_check/resources/schemas/check-quality.schema.json"

    # Malformed python-quality.json -> JSON and text CLI modes include kit_provenance.
    bad_py = tmp_path / "python-quality-bad.json"
    bad_py.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")

    py_json_proc = _run_cli(py_validator, [str(bad_py), "--profile", "pr", "--json"])
    assert py_json_proc.returncode == 1
    py_json = json.loads(py_json_proc.stdout)
    assert py_json["status"] == "BLOCKED"
    assert py_json["kit_provenance"]["name"] == "d3nexus"
    assert py_json["kit_provenance"]["version"] == expected_version
    assert py_json["kit_provenance"]["schema"] == py_schema_rel

    py_text_proc = _run_cli(py_validator, [str(bad_py), "--profile", "pr"])
    assert py_text_proc.returncode == 1
    py_header = py_text_proc.stdout.splitlines()[0]
    assert f"[kit=d3nexus@{expected_version}, schema={py_schema_rel}]" in py_header

    # Valid python-quality.json -> PASS outputs unchanged (no kit_provenance).
    good_py = tmp_path / "python-quality-good.json"
    good_py.write_text(json.dumps(_minimal_stack_manifest("python")), encoding="utf-8")
    py_pass_json_proc = _run_cli(
        py_validator, [str(good_py), "--profile", "pr", "--json"]
    )
    assert py_pass_json_proc.returncode == 0
    py_pass_json = json.loads(py_pass_json_proc.stdout)
    assert py_pass_json["status"] == "PASS"
    assert "kit_provenance" not in py_pass_json

    py_pass_text_proc = _run_cli(py_validator, [str(good_py), "--profile", "pr"])
    assert py_pass_text_proc.returncode == 0
    assert "kit=" not in py_pass_text_proc.stdout
    assert py_pass_text_proc.stdout.strip().startswith("PASS: python-quality")

    # Malformed check_quality.json -> JSON and text (--compact) modes include kit_provenance.
    bad_reg = tmp_path / "check_quality_bad.json"
    bad_reg.write_text(
        json.dumps({"schema_version": 1, "base_ref": "bad ref", "providers": []}),
        encoding="utf-8",
    )

    reg_json_proc = _run_cli(
        CONTRACT_SCRIPT, ["registry", str(bad_reg), "--profile", "pr", "--json"]
    )
    assert reg_json_proc.returncode == 1
    reg_json = json.loads(reg_json_proc.stdout)
    assert reg_json["status"] == "BLOCKED"
    assert reg_json["kit_provenance"]["name"] == "d3nexus"
    assert reg_json["kit_provenance"]["version"] == expected_version
    assert reg_json["kit_provenance"]["schema"] == reg_schema_rel

    reg_text_proc = _run_cli(
        CONTRACT_SCRIPT, ["registry", str(bad_reg), "--profile", "pr", "--compact"]
    )
    assert reg_text_proc.returncode == 1
    reg_header = reg_text_proc.stdout.splitlines()[0]
    assert f"[kit=d3nexus@{expected_version}, schema={reg_schema_rel}]" in reg_header

    # Valid check_quality.json -> PASS outputs unchanged.
    good_reg = tmp_path / "check_quality_good.json"
    good_reg.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "develop",
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    reg_pass_json_proc = _run_cli(
        CONTRACT_SCRIPT, ["registry", str(good_reg), "--profile", "pr", "--json"]
    )
    assert reg_pass_json_proc.returncode == 0
    reg_pass_json = json.loads(reg_pass_json_proc.stdout)
    assert reg_pass_json["status"] == "PASS"
    assert "kit_provenance" not in reg_pass_json

    reg_pass_text_proc = _run_cli(
        CONTRACT_SCRIPT, ["registry", str(good_reg), "--profile", "pr", "--compact"]
    )
    assert reg_pass_text_proc.returncode == 0
    assert "kit=" not in reg_pass_text_proc.stdout
    assert reg_pass_text_proc.stdout.strip().startswith("PASS: registry")

    # Direct read_kit_provenance edge cases (abs path, None, unreadable plugin.json).
    abs_prov = common_mod.read_kit_provenance(QC_SCHEMAS / "check-quality.schema.json")
    assert abs_prov["schema"] == reg_schema_rel
    none_prov = common_mod.read_kit_provenance()
    assert none_prov["name"] == "d3nexus"
    assert none_prov["version"] == expected_version
    assert "schema" not in none_prov

    orig_read_text = Path.read_text

    def _fail_plugin_read(self: Path, *args: Any, **kwargs: Any) -> str:
        if self.name == "plugin.json":
            raise OSError("missing")
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _fail_plugin_read)
    fallback_prov = common_mod.read_kit_provenance()
    assert fallback_prov["name"] == "d3nexus"
    assert fallback_prov["version"] == "unknown"

    # Non-schema validator label renders [kit=name@version] without schema field.
    no_schema_out = common_mod.format_validator_cli_output(
        "invocation",
        "pr",
        {"status": "BLOCKED", "findings": [{"code": "bad", "message": "oops"}]},
    )
    assert "[kit=d3nexus@unknown]" in no_schema_out.splitlines()[0]

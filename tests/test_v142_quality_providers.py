"""TDD suite for v1.4.2 quality provider fixes (#2328, #2293, #2310)."""

from __future__ import annotations

from collections import namedtuple
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import time
from typing import Any
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
RUST_SCRIPTS = REPO_ROOT / "skills" / "rust-quality-check" / "resources" / "scripts"
FLUTTER_SCRIPTS = (
    REPO_ROOT / "skills" / "flutter-quality-check" / "resources" / "scripts"
)
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
GATE4_SPEED_GUIDE = (
    REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
)

for _dir in (WEB_SCRIPTS, RUST_SCRIPTS, FLUTTER_SCRIPTS, QC_SCRIPTS):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import audit_ui_state_and_styles as ui_audit  # noqa: E402
import run_playwright_harness as pw_harness  # noqa: E402
import validate_flutter_quality as flutter_q  # noqa: E402
import validate_quality_contract as qc_contract  # noqa: E402
import validate_rust_quality as rust_q  # noqa: E402

DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _init_monorepo_with_baseline_ui_debt(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "config", "user.email", "v142@example.com")
    _git(repo, "config", "user.name", "V142 Tester")

    web_app = repo / "apps" / "learning-web"
    (web_app / "src").mkdir(parents=True, exist_ok=True)
    (web_app / "src" / "style.css").write_text(
        ".valid-shell { display: block; }\n",
        encoding="utf-8",
    )
    # Pre-existing baseline orphaned class + duplicate phrase on develop
    (web_app / "src" / "page.html").write_text(
        '<!DOCTYPE html><html><head><link rel="stylesheet" href="style.css?v=1"></head>'
        '<body><div class="valid-shell legacy-baseline-orphan">'
        "<h2>DupHeading DupHeading</h2></div></body></html>\n",
        encoding="utf-8",
    )

    backend = repo / "crates" / "api" / "src"
    backend.mkdir(parents=True, exist_ok=True)
    (backend / "lib.rs").write_text("pub fn version() -> u32 { 1 }\n", encoding="utf-8")

    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Seed monorepo develop baseline")
    return web_app


# ---------------------------------------------------------------------------
# Observation #2328 Part A: Monorepo ui_review scope_unmodified short-circuit
# ---------------------------------------------------------------------------


def test_2328_monorepo_subproject_empty_diff_short_circuits_not_applicable(
    tmp_path: Path,
) -> None:
    """#2328: Backend-only branch in a monorepo short-circuits subproject ui_review as NOT_APPLICABLE."""
    repo = tmp_path / "monorepo"
    web_app = _init_monorepo_with_baseline_ui_debt(repo)

    # Clean develop commit itself (no repo diff vs develop) still audits full project
    base_res = ui_audit.run_all_ui_reviews(repo_root=web_app, base_ref="develop")
    assert base_res["status"] == "FAIL"
    assert base_res["total_findings"] >= 2

    # Backend-only feature branch modifies crates/api/src/lib.rs, zero changes in apps/learning-web
    _git(repo, "checkout", "-q", "-b", "feature/backend-only")
    (repo / "crates" / "api" / "src" / "lib.rs").write_text(
        "pub fn version() -> u32 { 2 }\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Update backend crate only")

    res = ui_audit.run_all_ui_reviews(repo_root=web_app, base_ref="develop")
    assert res["status"] == "NOT_APPLICABLE", f"Expected NOT_APPLICABLE, got {res}"
    assert res["not_applicable_reason"]["code"] == "scope_unmodified"
    assert res["modified_files_count"] == 0
    assert res["ui_modified_files_count"] == 0
    assert res["total_findings"] == 0
    assert res["findings"] == []

    # CLI exit code is 0 and prints UI Review: NOT_APPLICABLE
    proc = subprocess.run(
        [
            sys.executable,
            str(WEB_SCRIPTS / "audit_ui_state_and_styles.py"),
            "--project-root",
            "apps/learning-web",
            "--base-ref",
            "develop",
        ],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "UI Review: NOT_APPLICABLE" in proc.stdout


def test_2328_monorepo_dirty_outside_and_empty_commit_short_circuit_while_ui_change_audits(
    tmp_path: Path,
) -> None:
    """#2328: Dirty working-tree outside --project-root and empty branch commits short-circuit; UI edits still audit."""
    repo = tmp_path / "monorepo_cases"
    web_app = _init_monorepo_with_baseline_ui_debt(repo)

    # 1. Uncommitted edit outside apps/learning-web while on develop -> NOT_APPLICABLE
    (repo / "crates" / "api" / "src" / "lib.rs").write_text(
        "pub fn version() -> u32 { 99 }\n",
        encoding="utf-8",
    )
    dirty_res = ui_audit.run_all_ui_reviews(repo_root=web_app, base_ref="develop")
    assert dirty_res["status"] == "NOT_APPLICABLE"
    assert dirty_res["not_applicable_reason"]["code"] == "scope_unmodified"

    # Restore clean develop
    _git(repo, "checkout", "--", "crates/api/src/lib.rs")

    # 2. Diverged branch with empty commit (HEAD != merge_base) and 0 changed files -> NOT_APPLICABLE
    _git(repo, "checkout", "-q", "-b", "feature/empty-commit")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "Metadata commit")
    empty_commit_res = ui_audit.run_all_ui_reviews(
        repo_root=web_app, base_ref="develop"
    )
    assert empty_commit_res["status"] == "NOT_APPLICABLE"
    assert empty_commit_res["not_applicable_reason"]["code"] == "scope_unmodified"

    # 3. Actual UI file modification inside apps/learning-web runs scoped audit and catches new orphan
    (web_app / "src" / "page.html").write_text(
        '<!DOCTYPE html><html><head><link rel="stylesheet" href="style.css?v=1"></head>'
        '<body><div class="valid-shell legacy-baseline-orphan brand-new-orphan">'
        "<h2>DupHeading DupHeading</h2></div></body></html>\n",
        encoding="utf-8",
    )
    ui_edit_res = ui_audit.run_all_ui_reviews(repo_root=web_app, base_ref="develop")
    assert ui_edit_res["status"] == "FAIL"
    orphan_classes = [
        f.get("class")
        for f in ui_edit_res["findings"]
        if f.get("category") == "orphaned_class"
    ]
    assert "brand-new-orphan" in orphan_classes
    assert "legacy-baseline-orphan" not in orphan_classes


# ---------------------------------------------------------------------------
# Observation #2328 Part B: Worktree port probing & Playwright harness guards
# ---------------------------------------------------------------------------


def _bind_occupied_listener(
    host: str = "127.0.0.1", base_port: int = 20000, span: int = 10000
) -> tuple[socket.socket, int]:
    first = random.randrange(base_port + 200, base_port + span - 200)
    for candidate in range(first, base_port + span):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, candidate))
            sock.listen(5)
            return sock, candidate
        except OSError:
            sock.close()
    raise RuntimeError("Could not bind any test port in range")


def test_2328_port_availability_and_resolve_worktree_port_collision_probing() -> None:
    """#2328: is_port_available detects 127.0.0.1 and wildcard listeners; resolve_worktree_port advances past collisions."""
    sock_loopback, occupied_port = _bind_occupied_listener("127.0.0.1")
    try:
        assert pw_harness.is_port_available("127.0.0.1", occupied_port) is False
        worktree_id = f"{occupied_port - 20000:08x}"
        resolved = pw_harness.resolve_worktree_port(
            worktree_id, host="127.0.0.1", base_port=20000, span=10000
        )
        assert resolved != occupied_port
        assert 20000 <= resolved < 30000
        assert pw_harness.is_port_available("127.0.0.1", resolved) is True
    finally:
        sock_loopback.close()

    # Wildcard 0.0.0.0 daemon (e.g. cloudflared/proxy) also marks 127.0.0.1:<port> unavailable
    sock_wildcard, wildcard_port = _bind_occupied_listener("0.0.0.0")
    try:
        assert pw_harness.is_port_available("127.0.0.1", wildcard_port) is False
    finally:
        sock_wildcard.close()


def test_2328_playwright_harness_auto_worktree_port_and_foreign_daemon_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2328: run_playwright_suite substitutes {port} past occupied worktree hash and blocks pre-occupied explicit ports."""
    foreign_sock, occupied_port = _bind_occupied_listener("127.0.0.1")
    try:
        worktree_id = f"{occupied_port - 20000:08x}"
        monkeypatch.setenv("D3NEXUS_WORKTREE_ID", worktree_id)

        # 1. Explicit pre-occupied healthcheck_port with web_server_command MUST NOT falsely pass
        blocked_res = pw_harness.run_playwright_suite(
            test_command=[sys.executable, "-c", "import sys; sys.exit(0)"],
            cwd=tmp_path,
            web_server_command=[
                sys.executable,
                "-m",
                "http.server",
                str(occupied_port),
                "--bind",
                "127.0.0.1",
            ],
            healthcheck_port=occupied_port,
            timeout=3.0,
        )
        assert blocked_res["status"] == "BLOCKED"
        assert blocked_res["returncode"] == 1

        # 2. Explicit pre-occupied healthcheck_url port with web_server_command also BLOCKED
        blocked_url_res = pw_harness.run_playwright_suite(
            test_command=[sys.executable, "-c", "import sys; sys.exit(0)"],
            cwd=tmp_path,
            web_server_command=[
                sys.executable,
                "-m",
                "http.server",
                str(occupied_port),
                "--bind",
                "127.0.0.1",
            ],
            healthcheck_url=f"http://127.0.0.1:{occupied_port}/",
            timeout=3.0,
        )
        assert blocked_url_res["status"] == "BLOCKED"

        # 3. {port} + auto_worktree_port probes past occupied_port, launches server, and exports PORT/D3NEXUS_PLAYWRIGHT_PORT
        (tmp_path / "index.html").write_text("HARNESS_OK_2328\n", encoding="utf-8")
        client_check = (
            "import os, sys, urllib.request\n"
            "p = sys.argv[1]\n"
            "assert os.environ.get('D3NEXUS_PLAYWRIGHT_PORT') == p\n"
            "assert os.environ.get('PORT') == p\n"
            "body = urllib.request.urlopen(f'http://127.0.0.1:{p}/index.html').read().decode()\n"
            "assert 'HARNESS_OK_2328' in body\n"
        )
        pass_res = pw_harness.run_playwright_suite(
            test_command=[sys.executable, "-c", client_check, "{port}"],
            cwd=tmp_path,
            web_server_command=[
                sys.executable,
                "-m",
                "http.server",
                "{port}",
                "--bind",
                "127.0.0.1",
            ],
            healthcheck_url="http://127.0.0.1:{port}/index.html",
            timeout=10.0,
            auto_worktree_port=True,
        )
        assert pass_res["status"] == "PASS", f"Expected PASS, got {pass_res}"
        assert pass_res["port"] != occupied_port

        # 3b. CLI main() --auto-worktree-port flag also resolves collision-free port and exits 0
        server_py = tmp_path / "run_srv.py"
        server_py.write_text(
            "import http.server, os, socketserver, sys\n"
            "port = int(sys.argv[1])\n"
            "assert os.environ.get('PORT') == str(port)\n"
            "with socketserver.TCPServer(('127.0.0.1', port), http.server.SimpleHTTPRequestHandler) as httpd:\n"
            "    httpd.serve_forever()\n",
            encoding="utf-8",
        )
        client_py = tmp_path / "run_cli.py"
        client_py.write_text(client_check, encoding="utf-8")
        cli_rc = pw_harness.main(
            [
                "--cwd",
                str(tmp_path),
                "--auto-worktree-port",
                "--web-server-cmd",
                sys.executable,
                str(server_py),
                "{port}",
                "--healthcheck-url",
                "http://127.0.0.1:{port}/index.html",
                "--test-cmd",
                sys.executable,
                str(client_py),
                "{port}",
            ]
        )
        assert cli_rc == 0
    finally:
        foreign_sock.close()

    # 4. Early webServer crash on a free port aborts healthcheck immediately instead of waiting full timeout
    free_port = pw_harness.resolve_worktree_port(worktree_id)
    t0 = time.monotonic()
    crash_res = pw_harness.run_playwright_suite(
        test_command=[sys.executable, "-c", "import sys; sys.exit(0)"],
        cwd=tmp_path,
        web_server_command=[
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('EADDRINUSE simulated\\n'); sys.exit(1)",
        ],
        healthcheck_port=free_port,
        timeout=15.0,
    )
    elapsed = time.monotonic() - t0
    assert crash_res["status"] == "BLOCKED"
    assert "EADDRINUSE simulated" in crash_res["error"]
    assert elapsed < 5.0


def test_2328_gate4_speed_guide_documents_port_liveness_probing() -> None:
    """#2328: gate4-speed-guide.md documents probing 127.0.0.1:<candidate> / --auto-worktree-port."""
    guide_text = GATE4_SPEED_GUIDE.read_text(encoding="utf-8")
    assert "D3NEXUS_WORKTREE_ID" in guide_text
    assert "resolve_worktree_port" in guide_text or "--auto-worktree-port" in guide_text
    assert "127.0.0.1" in guide_text


# ---------------------------------------------------------------------------
# Observation #2293: Prune Rust incremental cache before cargo llvm-cov
# ---------------------------------------------------------------------------


def test_2293_maybe_prune_incremental_cache_for_coverage_thresholds_and_symlinks(
    tmp_path: Path,
) -> None:
    """#2293: Prunes debug/incremental under low disk headroom, respects CARGO_TARGET_DIR/env, and guards symlinks."""
    work_dir = tmp_path / "rust_ws"
    inc_main = work_dir / "target" / "debug" / "incremental" / "crate_a"
    inc_llvm = (
        work_dir / "target" / "llvm-cov-target" / "debug" / "incremental" / "crate_a"
    )
    deps_dir = work_dir / "target" / "debug" / "deps"
    src_dir = work_dir / "src"
    for d in (inc_main, inc_llvm, deps_dir, src_dir):
        d.mkdir(parents=True, exist_ok=True)
    (inc_main / "part.o").write_bytes(b"x" * 128)
    (inc_llvm / "part_cov.o").write_bytes(b"y" * 128)
    (deps_dir / "libfoo.rlib").write_bytes(b"keep")
    (src_dir / "lib.rs").write_text("pub fn f() {}\n", encoding="utf-8")

    # 1. Plenty of free space (25 GiB >= 10 GiB default) -> does not prune
    with mock.patch("shutil.disk_usage", return_value=DiskUsage(100, 75, 25 * 1024**3)):
        res_skip = rust_q.maybe_prune_incremental_cache_for_coverage(work_dir)
    assert res_skip["pruned"] is False
    assert inc_main.is_dir()
    assert inc_llvm.is_dir()

    # 2. Low free space (4 GiB < 10 GiB default) -> prunes both incremental dirs, keeps deps & tracked src
    with mock.patch("shutil.disk_usage", return_value=DiskUsage(100, 96, 4 * 1024**3)):
        res_pruned = rust_q.maybe_prune_incremental_cache_for_coverage(work_dir)
    assert res_pruned["pruned"] is True
    assert not (work_dir / "target" / "debug" / "incremental").exists()
    assert not (
        work_dir / "target" / "llvm-cov-target" / "debug" / "incremental"
    ).exists()
    assert (deps_dir / "libfoo.rlib").is_file()
    assert (src_dir / "lib.rs").is_file()
    assert res_pruned["note"]

    # 3. Honors CARGO_TARGET_DIR and D3NEXUS_LLVM_COV_MIN_FREE_BYTES env override
    custom_inc = work_dir / "custom_target" / "debug" / "incremental" / "crate_b"
    custom_inc.mkdir(parents=True, exist_ok=True)
    (custom_inc / "obj.o").write_bytes(b"z" * 64)
    env = {
        "CARGO_TARGET_DIR": "custom_target",
        "D3NEXUS_LLVM_COV_MIN_FREE_BYTES": str(20 * 1024**3),
    }
    with mock.patch("shutil.disk_usage", return_value=DiskUsage(100, 85, 15 * 1024**3)):
        res_env = rust_q.maybe_prune_incremental_cache_for_coverage(work_dir, env=env)
    assert res_env["pruned"] is True
    assert not (work_dir / "custom_target" / "debug" / "incremental").exists()

    # 4. Symlink guard: never follows symlinked incremental dir escaping outside target_dir
    outside_dir = tmp_path / "outside_cache"
    outside_dir.mkdir(parents=True, exist_ok=True)
    precious = outside_dir / "precious.bin"
    precious.write_bytes(b"do-not-delete")

    sym_target = work_dir / "sym_target" / "debug"
    sym_target.mkdir(parents=True, exist_ok=True)
    (sym_target / "incremental").symlink_to(outside_dir)

    with mock.patch("shutil.disk_usage", return_value=DiskUsage(100, 99, 1 * 1024**3)):
        res_sym = rust_q.maybe_prune_incremental_cache_for_coverage(
            work_dir,
            env={"CARGO_TARGET_DIR": "sym_target"},
        )
    assert res_sym["pruned"] is False
    assert precious.is_file()

    # 5. Non-existent target_dir probes nearest existing ancestor without raising OSError
    with mock.patch("shutil.disk_usage", return_value=DiskUsage(100, 99, 1 * 1024**3)):
        res_missing = rust_q.maybe_prune_incremental_cache_for_coverage(
            work_dir,
            env={"CARGO_TARGET_DIR": "not_created_yet/nested/target"},
        )
    assert res_missing["pruned"] is False
    assert res_missing["low_headroom"] is True


def test_2293_rust_run_capabilities_prunes_right_before_coverage_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2293: validate_rust_quality.run_capabilities prunes incremental cache right before coverage / llvm-cov."""
    repo = tmp_path / "rust_exec_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "r@example.com")
    _git(repo, "config", "user.name", "Rust Tester")
    (repo / ".gitignore").write_text("target/\nbuild/\n", encoding="utf-8")
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init rust")
    sha = _git(repo, "rev-parse", "HEAD").strip()

    inc_dir = repo / "target" / "debug" / "incremental" / "demo_hash"
    inc_dir.mkdir(parents=True, exist_ok=True)
    (inc_dir / "cache.bin").write_bytes(b"1234")

    # Force low headroom threshold higher than any disk via env var for deterministic hermetic test
    monkeypatch.setenv("D3NEXUS_LLVM_COV_MIN_FREE_BYTES", str(10**18))

    config: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            # During `check`, target/debug/incremental MUST still exist
            "check": [
                sys.executable,
                "-c",
                "import pathlib, sys; sys.exit(0 if pathlib.Path('target/debug/incremental').is_dir() else 1)",
            ],
            # Right before `coverage`, target/debug/incremental MUST have been pruned
            "coverage": {
                "command": [
                    sys.executable,
                    "-c",
                    "import pathlib, sys; sys.exit(0 if not pathlib.Path('target/debug/incremental').exists() else 1)",
                ],
                "threshold": 0.8,
            },
            "architecture": [sys.executable, "-c", "import sys; sys.exit(0)"],
        },
        "profiles": {
            "epic": ["check", "coverage", "architecture"],
        },
    }

    res = rust_q.run_capabilities(
        config=config,
        profile="epic",
        repository_sha=sha,
        repo_root=repo,
        provider_id="rust-core",
    )
    assert res["status"] == "PASS", f"Expected PASS, got {res}"
    contract = qc_contract.validate_provider_result(
        res,
        {
            "contract_version": 1,
            "profile": "epic",
            "repository_sha": sha,
            "provider_id": "rust-core",
            "base_ref": "main",
        },
    )
    assert contract["status"] == "PASS", contract


# ---------------------------------------------------------------------------
# Observation #2310: Reap orphaned flutter_tools test compiler bundles in TMPDIR
# ---------------------------------------------------------------------------


def _age_path(path: Path, seconds_ago: float) -> None:
    past = time.time() - seconds_ago
    for child in sorted(path.rglob("*"), reverse=True):
        if not child.is_symlink():
            os.utime(child, (past, past))
    if not path.is_symlink():
        os.utime(path, (past, past))


def test_2310_reap_orphaned_flutter_test_tmpdir_safety_filters(tmp_path: Path) -> None:
    """#2310: Reaps only stale unused flutter_tools.*/flutter_test_* dirs; preserves live, young, non-test, and symlinks."""
    profile_tmp = tmp_path / "ag_profile_tmp"
    profile_tmp.mkdir(parents=True, exist_ok=True)

    # 1. Stale orphaned compiler bundle -> REAP
    stale_compiler = profile_tmp / "flutter_tools.orphan1"
    (stale_compiler / "flutter_test_compiler.abc").mkdir(parents=True)
    (stale_compiler / "flutter_test_compiler.abc" / "app.dill").write_bytes(b"dill")
    _age_path(stale_compiler, 120.0)

    # 2. Stale orphaned listener bundle -> REAP
    stale_listener = profile_tmp / "flutter_tools.orphan2"
    (stale_listener / "flutter_test_listener.xyz").mkdir(parents=True)
    (stale_listener / "flutter_test_listener.xyz" / "listener.sock").write_bytes(b"s")
    _age_path(stale_listener, 120.0)

    # 3. Non-test flutter_tools dir (e.g. flutter run / resident dev server) -> KEEP
    non_test = profile_tmp / "flutter_tools.devrun"
    (non_test / "flutter_run.123").mkdir(parents=True)
    (non_test / "flutter_run.123" / "state").write_text("running", encoding="utf-8")
    _age_path(non_test, 300.0)

    # 4. Young flutter_tools test bundle (< min_age_seconds) -> KEEP
    young_test = profile_tmp / "flutter_tools.young"
    (young_test / "flutter_test_compiler.new").mkdir(parents=True)
    (young_test / "flutter_test_compiler.new" / "app.dill").write_bytes(b"fresh")

    # 5. Live flutter_tools test bundle with an open file descriptor -> KEEP
    live_test = profile_tmp / "flutter_tools.live"
    (live_test / "flutter_test_compiler.live").mkdir(parents=True)
    live_file = live_test / "flutter_test_compiler.live" / "incremental.dill"
    live_file.write_bytes(b"in-use")
    _age_path(live_test, 300.0)

    # 6. Symlinked flutter_tools.* entry pointing outside -> KEEP & do not follow
    outside_bundle = tmp_path / "outside_flutter_bundle"
    (outside_bundle / "flutter_test_compiler.ext").mkdir(parents=True)
    _age_path(outside_bundle, 300.0)
    (profile_tmp / "flutter_tools.symlinked").symlink_to(outside_bundle)

    # 7. Unrelated directory in TMPDIR -> KEEP
    unrelated = profile_tmp / "other_cache.123"
    (unrelated / "flutter_test_compiler.ignored").mkdir(parents=True)
    _age_path(unrelated, 300.0)

    with live_file.open("rb") as _held_fd:
        reaped = flutter_q.reap_orphaned_flutter_test_tmpdir(
            profile_tmp, min_age_seconds=30.0
        )

    reaped_names = {p.name for p in reaped}
    assert reaped_names == {"flutter_tools.orphan1", "flutter_tools.orphan2"}
    assert not stale_compiler.exists()
    assert not stale_listener.exists()
    assert non_test.is_dir()
    assert young_test.is_dir()
    assert live_test.is_dir()
    assert outside_bundle.is_dir()
    assert unrelated.is_dir()


def test_2310_lsof_error_and_missing_lsof_fallback_floor(tmp_path: Path) -> None:
    """#2310: Keeps bundles when lsof reports open FDs or errors, and uses 3600s stale floor when lsof is absent."""
    profile_tmp = tmp_path / "lsof_cases"
    profile_tmp.mkdir()

    candidate = profile_tmp / "flutter_tools.case1"
    (candidate / "flutter_test_compiler.1").mkdir(parents=True)
    _age_path(candidate, 120.0)

    # 1. lsof exit 1 with stderr error -> skip safely (do NOT reap)
    err_proc = subprocess.CompletedProcess(
        args=["lsof"], returncode=1, stdout="", stderr="lsof: status error\n"
    )
    with (
        mock.patch("shutil.which", return_value="/usr/sbin/lsof"),
        mock.patch("subprocess.run", return_value=err_proc),
    ):
        assert (
            flutter_q.reap_orphaned_flutter_test_tmpdir(
                profile_tmp, min_age_seconds=30.0
            )
            == []
        )
    assert candidate.is_dir()

    # 2. lsof exit 1 with non-empty stdout (macOS non-root open FD hit) -> KEEP
    hit_proc = subprocess.CompletedProcess(
        args=["lsof"],
        returncode=1,
        stdout="COMMAND PID USER FD TYPE\ndart 99 u 3r REG\n",
        stderr="",
    )
    with (
        mock.patch("shutil.which", return_value="/usr/sbin/lsof"),
        mock.patch("subprocess.run", return_value=hit_proc),
    ):
        assert (
            flutter_q.reap_orphaned_flutter_test_tmpdir(
                profile_tmp, min_age_seconds=30.0
            )
            == []
        )
    assert candidate.is_dir()

    # 3. lsof unavailable: 120s (< 3600s conservative floor) -> KEEP; 3700s (>= 3600s) -> REAP
    with mock.patch("shutil.which", return_value=None):
        assert (
            flutter_q.reap_orphaned_flutter_test_tmpdir(
                profile_tmp, min_age_seconds=30.0
            )
            == []
        )
        assert candidate.is_dir()

        _age_path(candidate, 3700.0)
        reaped_no_lsof = flutter_q.reap_orphaned_flutter_test_tmpdir(
            profile_tmp, min_age_seconds=30.0
        )
        assert [p.name for p in reaped_no_lsof] == ["flutter_tools.case1"]
        assert not candidate.exists()


def test_2310_flutter_run_capabilities_reaps_before_and_after_test_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2310: validate_flutter_quality.run_capabilities reaps orphaned flutter_tools test dirs before and after test/coverage."""
    repo = tmp_path / "flutter_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "f@example.com")
    _git(repo, "config", "user.name", "Flutter Tester")
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    (repo / "pubspec.yaml").write_text("name: demo_app\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init flutter")
    sha = _git(repo, "rev-parse", "HEAD").strip()

    isolated_tmp = tmp_path / "isolated_tmpdir"
    isolated_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(isolated_tmp))

    # Pre-existing orphan in TMPDIR before test capability starts
    pre_orphan = isolated_tmp / "flutter_tools.pre_existing"
    (pre_orphan / "flutter_test_compiler.pre").mkdir(parents=True)
    _age_path(pre_orphan, 180.0)

    test_script = (
        "import os, pathlib, sys, time\n"
        "tmp = pathlib.Path(os.environ['TMPDIR'])\n"
        "# Pre-existing orphan must already be reaped before test runs\n"
        "assert not (tmp / 'flutter_tools.pre_existing').exists(), 'pre_existing not reaped'\n"
        "# Simulate leaked orphan left behind after test exits\n"
        "post = tmp / 'flutter_tools.post_leaked' / 'flutter_test_compiler.post'\n"
        "post.mkdir(parents=True)\n"
        "past = time.time() - 180.0\n"
        "os.utime(post, (past, past))\n"
        "os.utime(post.parent, (past, past))\n"
    )

    config: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "format": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "analyze": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "test": [sys.executable, "-c", test_script],
        },
        "profiles": {
            "pr": ["format", "analyze", "test"],
        },
    }

    res = flutter_q.run_capabilities(
        config=config,
        profile="pr",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
    )
    assert res["status"] == "PASS", f"Expected PASS, got {res}"
    assert not (isolated_tmp / "flutter_tools.post_leaked").exists()
    contract = qc_contract.validate_provider_result(
        res,
        {
            "contract_version": 1,
            "profile": "pr",
            "repository_sha": sha,
            "provider_id": "flutter-core",
            "base_ref": "main",
        },
    )
    assert contract["status"] == "PASS", contract

    # Failing coverage command that runs tests ALSO reaps post-run leaked bundle in finally
    fail_cov_script = (
        "import os, pathlib, sys, time\n"
        "tmp = pathlib.Path(os.environ['TMPDIR'])\n"
        "leaked = tmp / 'flutter_tools.cov_leaked' / 'flutter_test_listener.cov'\n"
        "leaked.mkdir(parents=True)\n"
        "past = time.time() - 180.0\n"
        "os.utime(leaked, (past, past))\n"
        "os.utime(leaked.parent, (past, past))\n"
        "sys.exit(1)\n"
    )
    cov_config: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "boundaries": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "test": [sys.executable, "-c", "import sys; sys.exit(0)"],
            "coverage": {
                "command": [sys.executable, "-c", fail_cov_script, "flutter_test_cov"],
                "threshold": 0.8,
            },
        },
        "profiles": {
            "epic": ["boundaries", "test", "coverage"],
        },
    }
    cov_res = flutter_q.run_capabilities(
        config=cov_config,
        profile="epic",
        repository_sha=sha,
        repo_root=repo,
        provider_id="flutter-core",
    )
    assert cov_res["status"] == "FAIL"
    assert not (isolated_tmp / "flutter_tools.cov_leaked").exists()

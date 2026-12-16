"""Integration and unit tests for Task 03: quota reset telemetry, stack-aware charter CLI, and check-tasks badge.

Covers BDD Scenarios:
- LFWH-HP-03: Stack-aware charter init generates matched globs across Rust, Python, and Flutter layouts
  and check-tasks renders charter tier and back-pressure.
- LFWH-EC-03: dev_config.py quota-check preserves quota_line verbatim while surfacing 5H and 7D reset
  timestamps in JSON and text output.
- LFWH-FR-02: project_charter.py init refuses to overwrite an existing charter without --force and
  rejects invalid --tier values with exit code 2.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
PROJECT_CHARTER_SCRIPT = SCRIPTS_DIR / "project_charter.py"
CHECK_TASKS_SCRIPT = (
    REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts" / "check_tasks.py"
)
_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _clean_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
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
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", "--all")
    _git(repo, "commit", "-q", "-m", "[TEST] Seed fixture repository")
    return repo


def _create_session_store_db(
    real_home: Path,
    rows: list[tuple[str, int, int, float, int, int, int]],
) -> Path:
    db_path = real_home / ".devtool" / "state" / ".session_store.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS session_store (
                profile_hash TEXT PRIMARY KEY,
                reset_5h INTEGER NOT NULL,
                reset_weekly INTEGER NOT NULL,
                fraction_5h REAL NOT NULL,
                last_checked INTEGER NOT NULL,
                last_ping INTEGER NOT NULL,
                is_active INTEGER NOT NULL
            );
            """
        )
        con.executemany(
            """
            INSERT INTO session_store (
                profile_hash, reset_5h, reset_weekly, fraction_5h,
                last_checked, last_ping, is_active
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            rows,
        )
        con.commit()
    finally:
        con.close()
    return db_path


def test_lfwh_hp_03_stack_aware_charter_init_and_check_tasks_badge(
    tmp_path: Path,
) -> None:
    """[LFWH-HP-03] [Tier C - Integration] Stack-aware charter init and check-tasks badge."""
    pc = _load_module("project_charter", PROJECT_CHARTER_SCRIPT)
    isolated_home = tmp_path / "isolated_home"
    isolated_home.mkdir()
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    rust_repo = _init_git_repo(
        workspace / "rust_web_repo",
        {
            "Cargo.toml": '[workspace]\nmembers = ["crates/core"]\n',
            "crates/core/Cargo.toml": '[package]\nname = "core"\nversion = "0.1.0"\n',
            "migrations/001.sql": "CREATE TABLE items (id INT);\n",
            "shared-contracts/api.md": "# API Contract\n",
            ".agents/quality/rust-quality.json": '{"version": 1}\n',
            "src/main.rs": "fn main() {}\n",
        },
    )
    python_repo = _init_git_repo(
        workspace / "python_repo",
        {
            "pyproject.toml": '[project]\nname = "demo"\nversion = "0.1.0"\n',
            "alembic.ini": "[alembic]\nscript_location = migrations\n",
            "migrations/v1.py": "def upgrade(): pass\n",
            "app/main.py": "print('ok')\n",
        },
    )
    flutter_repo = _init_git_repo(
        workspace / "flutter_repo",
        {
            "pubspec.yaml": "name: demo_app\n",
            "packages/native_security/lib/pin.dart": "class Pin {}\n",
            "android/app/build.gradle": "android {}\n",
            "lib/main.dart": "void main() {}\n",
        },
    )

    expectations: list[tuple[Path, set[str], set[str]]] = [
        (
            rust_repo,
            {
                "Cargo.toml",
                "crates/*/Cargo.toml",
                "migrations/**",
                "shared-contracts/**",
                ".agents/quality/**",
            },
            {"pyproject.toml", "pubspec.yaml", "alembic.ini"},
        ),
        (
            python_repo,
            {"pyproject.toml", "alembic.ini", "migrations/**"},
            {"Cargo.toml", "pubspec.yaml", "shared-contracts/**"},
        ),
        (
            flutter_repo,
            {
                "pubspec.yaml",
                "packages/native_security/**",
                "android/app/build.gradle*",
            },
            {"Cargo.toml", "pyproject.toml", "migrations/**"},
        ),
    ]

    cli_env = _clean_git_env(
        {"HOME": str(isolated_home), "REAL_HOME": str(isolated_home)}
    )

    for repo, required_globs, forbidden_globs in expectations:
        proc = subprocess.run(
            [sys.executable, str(PROJECT_CHARTER_SCRIPT), "init", "--repo", str(repo)],
            env=cli_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"init failed for {repo.name}: {proc.stderr}"

        charter_file = repo / ".agents" / "config" / "charter.json"
        assert charter_file.is_file()
        raw_text = charter_file.read_text(encoding="utf-8")
        charter = pc.parse_charter(raw_text)
        assert charter.tier == "client-production"

        tracked = [
            line.strip()
            for line in _git(repo, "ls-files").stdout.splitlines()
            if line.strip()
        ]
        assert charter.load_bearing_paths
        assert required_globs.issubset(set(charter.load_bearing_paths))
        assert forbidden_globs.isdisjoint(set(charter.load_bearing_paths))
        for glob in charter.load_bearing_paths:
            assert any(pc.path_matches(glob, rel) for rel in tracked), (
                f"glob {glob!r} matched 0 tracked files in {repo.name}"
            )

        ct_proc = subprocess.run(
            [
                sys.executable,
                str(CHECK_TASKS_SCRIPT),
                "--workspace-root",
                str(workspace),
                "--no-color",
                repo.name,
            ],
            env=cli_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert ct_proc.returncode == 0, ct_proc.stderr
        assert (
            "Charter: tier=client-production | Back-Pressure: ok (0/3)"
            in ct_proc.stdout
        )

    json_proc = subprocess.run(
        [
            sys.executable,
            str(CHECK_TASKS_SCRIPT),
            "--workspace-root",
            str(workspace),
            "--json",
        ],
        env=cli_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert json_proc.returncode == 0, json_proc.stderr
    graph = json.loads(json_proc.stdout)
    by_name = {item["name"]: item for item in graph["repos"]}
    for repo, _, _ in expectations:
        entry = by_name[repo.name]
        assert entry["charter_tier"] == "client-production"
        assert entry["back_pressure"] == {"status": "ok", "awaiting": 0, "limit": 3}


def test_lfwh_ec_03_quota_check_preserves_quota_line_and_surfaces_resets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[LFWH-EC-03] [Tier C - Integration] quota-check keeps quota_line verbatim and adds resets."""
    dc = _load_module("dev_config", DEV_CONFIG_SCRIPT)
    real_home = tmp_path / "real_home"
    project = tmp_path / "project"
    real_home.mkdir()
    project.mkdir()

    def _fetcher_with_resets(_cli: str) -> dict[str, Any]:
        return {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.85, "resets_at": "2026-12-16T15:00:00Z"},
            "geminiWeekly": {"fraction": 0.78, "resetTime": "2026-12-20T00:00:00Z"},
        }

    rc_json = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=True,
        fetcher=_fetcher_with_resets,
        real_home=real_home,
    )
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    entry = payload["personas"][0]
    assert entry["quota_line"] == "5H=85.0% 7D=78.0%"
    assert entry["resets"] == {
        "5h": "2026-12-16T15:00:00Z",
        "7d": "2026-12-20T00:00:00Z",
    }

    rc_text = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=False,
        fetcher=_fetcher_with_resets,
        real_home=real_home,
    )
    assert rc_text == 0
    text_out = capsys.readouterr().out
    assert (
        "5H=85.0% 7D=78.0%; resets: 5H=2026-12-16T15:00:00Z, 7D=2026-12-20T00:00:00Z"
        in text_out
    )

    def _fetcher_without_resets(_cli: str) -> dict[str, Any]:
        return {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.85},
            "geminiWeekly": {"fraction": 0.78},
        }

    rc_no_reset_json = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=True,
        fetcher=_fetcher_without_resets,
        real_home=real_home,
    )
    assert rc_no_reset_json == 0
    no_reset_payload = json.loads(capsys.readouterr().out)
    assert no_reset_payload["personas"][0]["quota_line"] == "5H=85.0% 7D=78.0%"
    assert no_reset_payload["personas"][0]["resets"] == {}

    rc_no_reset_text = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=False,
        fetcher=_fetcher_without_resets,
        real_home=real_home,
    )
    assert rc_no_reset_text == 0
    no_reset_text = capsys.readouterr().out
    assert "resets:" not in no_reset_text
    assert "[5H=85.0% 7D=78.0%]" in no_reset_text


def test_lfwh_fr_02_charter_init_refuses_overwrite_and_invalid_tier(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[LFWH-FR-02] [Tier C - Integration] charter init refuses overwrite without --force and rejects invalid --tier."""
    pc = _load_module("project_charter", PROJECT_CHARTER_SCRIPT)
    repo = _init_git_repo(
        tmp_path / "existing_repo",
        {
            "pyproject.toml": '[project]\nname = "existing"\n',
            ".agents/config/charter.json": '{"schema_version": 1, "tier": "revival"}\n',
        },
    )
    charter_path = repo / ".agents" / "config" / "charter.json"
    original_bytes = charter_path.read_bytes()

    rc_no_force = pc.main(["init", "--repo", str(repo)])
    err_no_force = capsys.readouterr().err
    assert rc_no_force == 2
    assert "error:" in err_no_force
    assert charter_path.read_bytes() == original_bytes

    rc_bad_tier = pc.main(
        ["init", "--repo", str(repo), "--tier", "enterprise", "--force"]
    )
    err_bad_tier = capsys.readouterr().err
    assert rc_bad_tier == 2
    assert "error:" in err_bad_tier
    assert charter_path.read_bytes() == original_bytes

    rc_bad_max = pc.main(
        ["init", "--repo", str(repo), "--max-awaiting", "0", "--force"]
    )
    err_bad_max = capsys.readouterr().err
    assert rc_bad_max == 2
    assert "error:" in err_bad_max
    assert charter_path.read_bytes() == original_bytes

    rc_force = pc.main(["init", "--repo", str(repo), "--tier", "oss", "--force"])
    out_force = capsys.readouterr().out
    assert rc_force == 0
    assert "tier=oss" in out_force
    updated = pc.load_charter(repo)
    assert updated is not None
    assert updated.tier == "oss"
    assert updated.load_bearing_paths == ("pyproject.toml",)


def test_extract_quota_resets_buckets_formats_and_pool_mode(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exercise _extract_quota_resets across bucket aliases, timestamps, relative seconds, and agy pool mode."""
    dc = _load_module("dev_config", DEV_CONFIG_SCRIPT)
    real_home = tmp_path / "real_home"
    project = tmp_path / "project"
    real_home.mkdir()
    project.mkdir()

    prog_binding = dc._pc.resolve_persona("programmer", project, real_home=real_home)
    arch_binding = dc._pc.resolve_persona(
        "ai_architect_reviewer", project, real_home=real_home
    )

    assert dc._extract_quota_resets(prog_binding, {}) == {}
    assert dc._extract_quota_resets(
        prog_binding,
        {
            "gemini5h": {"resets_at": 1_797_433_200},
            "geminiWeekly": {"reset_after_seconds": 5400},
        },
    ) == {"5h": "2026-12-16T15:00:00Z", "7d": "1h30m"}

    assert dc._extract_quota_resets(
        prog_binding,
        {
            "five_hour": {"reset_after_seconds": 900},
            "weekly": {"reset_after_seconds": 45},
        },
    ) == {"5h": "15m", "7d": "45s"}

    assert dc._extract_quota_resets(
        prog_binding,
        {
            "reset_5h": "1797433200",
            "reset_weekly": 0,
            "five_h": {"reset_time": ""},
            "primary_window": {"resets_at": True},
        },
    ) == {"5h": "2026-12-16T15:00:00Z"}

    # Argon binding prefers argonWeekly over geminiWeekly when both exist
    assert dc._extract_quota_resets(
        arch_binding,
        {
            "argonWeekly": {"reset_time": "2026-12-22T00:00:00Z"},
            "geminiWeekly": {"reset_time": "2026-12-20T00:00:00Z"},
        },
    ) == {"7d": "2026-12-22T00:00:00Z"}

    # Claude binding prefers claude5h/claudeWeekly
    claude_project = tmp_path / "claude_project"
    claude_project.mkdir()
    assert (
        dc.cmd_preset(
            claude_project,
            name="all-claude",
            scope="project",
            real_home=real_home,
        )
        == 0
    )
    capsys.readouterr()
    claude_binding = dc._pc.resolve_persona(
        "programmer", claude_project, real_home=real_home
    )
    assert claude_binding.cli == "claude"
    assert dc._extract_quota_resets(
        claude_binding,
        {
            "claude5h": {"resets_at": "2026-12-16T16:00:00Z"},
            "claudeWeekly": {"resetTime": "2026-12-23T00:00:00Z"},
        },
    ) == {"5h": "2026-12-16T16:00:00Z", "7d": "2026-12-23T00:00:00Z"}

    # Pooled agy quota-check surfaces resets from chosen profile
    (real_home / "antigravity_homes" / "alpha").mkdir(parents=True, exist_ok=True)
    assert (
        dc.cmd_profiles_add(
            project,
            name="alpha",
            priority=1,
            max_concurrent=2,
            real_home=real_home,
        )
        == 0
    )
    capsys.readouterr()

    def _pool_fetcher(_profile: str) -> dict[str, Any]:
        return {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.9, "resets_at": "2026-12-16T18:00:00Z"},
            "geminiWeekly": {"fraction": 0.8, "resetTime": "2026-12-21T00:00:00Z"},
        }

    rc_pool = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=True,
        fetcher=_pool_fetcher,
        resident_probe=lambda _p: False,
        real_home=real_home,
    )
    assert rc_pool == 0
    pool_out = json.loads(capsys.readouterr().out)
    assert pool_out["personas"][0]["quota_line"] == "profile=alpha (5H=90.0% 7D=80.0%)"
    assert pool_out["personas"][0]["resets"] == {
        "5h": "2026-12-16T18:00:00Z",
        "7d": "2026-12-21T00:00:00Z",
    }

    # Pool exhausted returns empty resets dict
    rc_exhausted = dc.cmd_quota_check(
        project,
        personas=("programmer",),
        json_output=True,
        fetcher=lambda _p: {"status": "ACTIVE", "gemini5h": {"fraction": 0.05}},
        resident_probe=lambda _p: False,
        real_home=real_home,
    )
    assert rc_exhausted == 2
    exhausted_out = json.loads(capsys.readouterr().out)
    assert exhausted_out["personas"][0]["resets"] == {}


def test_extract_cached_quota_snapshot_readonly_missing_and_corrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify extract_cached_quota_snapshot on read-only DB, missing DB (no creation), empty DB, and corrupt DB."""
    dc = _load_module("dev_config", DEV_CONFIG_SCRIPT)

    # 1. Missing DB returns None without creating any files or directories
    missing_home = tmp_path / "missing_home"
    missing_home.mkdir()
    assert dc.extract_cached_quota_snapshot(real_home=missing_home) is None
    assert not (missing_home / ".devtool").exists()

    # 2. Populated read-only DB returns canonical snapshot ordered by is_active DESC, last_checked DESC
    ro_home = tmp_path / "ro_home"
    ro_home.mkdir()
    db_path = _create_session_store_db(
        ro_home,
        [
            (
                "inactive_new",
                1_797_440_000,
                1_797_900_000,
                0.92,
                1_797_430_000,
                1_797_430_000,
                0,
            ),
            (
                "active_old",
                1_797_433_200,
                1_797_724_800,
                0.45,
                1_797_420_000,
                1_797_420_000,
                1,
            ),
            (
                "active_new",
                1_797_436_800,
                1_797_811_200,
                0.725,
                1_797_425_000,
                1_797_425_000,
                1,
            ),
        ],
    )
    os.chmod(db_path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    try:
        snap = dc.extract_cached_quota_snapshot(real_home=ro_home)
        assert snap == {
            "records": 3,
            "active_records": 2,
            "max_fraction_5h": 0.92,
            "min_fraction_5h": 0.45,
            "reset_5h": 1_797_436_800,
            "reset_weekly": 1_797_811_200,
            "last_checked": 1_797_425_000,
            "resets": {
                "5h": "2026-12-16T16:00:00Z",
                "7d": "2026-12-21T00:00:00Z",
            },
        }

        # Verify REAL_HOME environment override wins even when HOME sits under /antigravity_homes/<profile>
        monkeypatch.setenv("REAL_HOME", str(ro_home))
        monkeypatch.setenv("HOME", str(tmp_path / "antigravity_homes" / "trananh"))
        env_snap = dc.extract_cached_quota_snapshot()
        assert env_snap == snap

        # Verify REAL_HOME containing /antigravity_homes/<profile> strips profile segment
        monkeypatch.setenv("REAL_HOME", str(ro_home / "antigravity_homes" / "trananh"))
        stripped_snap = dc.extract_cached_quota_snapshot()
        assert stripped_snap == snap
    finally:
        os.chmod(db_path, stat.S_IRUSR | stat.S_IWUSR)

    # 3. Empty session_store table returns None
    empty_home = tmp_path / "empty_home"
    empty_home.mkdir()
    _create_session_store_db(empty_home, [])
    assert dc.extract_cached_quota_snapshot(real_home=empty_home) is None

    # 4. Zero timestamps in session_store yield empty resets dict
    zero_home = tmp_path / "zero_home"
    zero_home.mkdir()
    _create_session_store_db(
        zero_home,
        [("zero_row", 0, 0, 0.5, 1_797_425_000, 1_797_425_000, 1)],
    )
    zero_snap = dc.extract_cached_quota_snapshot(real_home=zero_home)
    assert zero_snap is not None
    assert zero_snap["resets"] == {}

    # 5. Corrupt DB file returns None
    corrupt_home = tmp_path / "corrupt_home"
    corrupt_db = corrupt_home / ".devtool" / "state" / ".session_store.db"
    corrupt_db.parent.mkdir(parents=True, exist_ok=True)
    corrupt_db.write_bytes(b"not a valid sqlite database payload")
    assert dc.extract_cached_quota_snapshot(real_home=corrupt_home) is None


def test_project_charter_cli_show_validate_dry_run_and_oss_detection(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exercise project_charter.py show, validate, init --dry-run, oss auto-detection, and error paths."""
    pc = _load_module("project_charter", PROJECT_CHARTER_SCRIPT)

    # Kit-like non-git directory with plugin.json, skills/**/*.md, and *.vi.md mirror (must be skipped)
    kit_dir = tmp_path / "kit_dir"
    (kit_dir / "plugin.json").parent.mkdir(parents=True, exist_ok=True)
    (kit_dir / "plugin.json").write_text('{"name": "demo"}\n', encoding="utf-8")
    (kit_dir / "skills" / "alpha").mkdir(parents=True, exist_ok=True)
    (kit_dir / "skills" / "alpha" / "SKILL.md").write_text(
        "# Alpha\n", encoding="utf-8"
    )
    (kit_dir / "skills" / "alpha" / "SKILL.vi.md").write_text(
        "# VI\n", encoding="utf-8"
    )
    (kit_dir / "rules").mkdir(parents=True, exist_ok=True)
    (kit_dir / "rules" / "CORE.md").write_text("# Rule\n", encoding="utf-8")
    (kit_dir / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")

    # Absent charter: show, show --json, validate all succeed with code 0
    assert pc.main(["show", "--repo", str(kit_dir)]) == 0
    assert "charter: absent" in capsys.readouterr().out

    assert pc.main(["show", "--repo", str(kit_dir), "--json"]) == 0
    absent_json = json.loads(capsys.readouterr().out)
    assert absent_json["present"] is False
    assert absent_json["tier"] == "none"

    assert pc.main(["validate", "--repo", str(kit_dir)]) == 0
    assert "charter: absent" in capsys.readouterr().out

    # Dry-run prints scaffolded JSON without creating file
    assert pc.main(["init", "--repo", str(kit_dir), "--dry-run"]) == 0
    dry_doc = json.loads(capsys.readouterr().out)
    assert dry_doc["tier"] == "oss"
    assert "plugin.json" in dry_doc["load_bearing_paths"]
    assert "rules/**" in dry_doc["load_bearing_paths"]
    assert dry_doc["behaviour_doc_paths"] == [
        "skills/**/*.md",
        "rules/**/*.md",
        "AGENTS.md",
    ]
    assert not (kit_dir / ".agents" / "config" / "charter.json").exists()

    # Actual init writes file; show --json & validate succeed
    assert pc.main(["init", "--repo", str(kit_dir)]) == 0
    capsys.readouterr()
    assert pc.main(["show", "--repo", str(kit_dir), "--json"]) == 0
    present_json = json.loads(capsys.readouterr().out)
    assert present_json["present"] is True
    assert present_json["tier"] == "oss"

    assert pc.main(["show", "--repo", str(kit_dir)]) == 0
    assert "charter: tier=oss" in capsys.readouterr().out

    assert pc.main(["validate", "--repo", str(kit_dir)]) == 0
    assert "charter: tier=oss" in capsys.readouterr().out

    # Invalid charter on disk returns 1 for show and validate
    (kit_dir / ".agents" / "config" / "charter.json").write_text(
        "{invalid json", encoding="utf-8"
    )
    assert pc.main(["show", "--repo", str(kit_dir)]) == 1
    assert "error:" in capsys.readouterr().err
    assert pc.main(["validate", "--repo", str(kit_dir)]) == 1
    assert "error:" in capsys.readouterr().err

    # Non-existent repo path returns 2
    assert pc.main(["show", "--repo", str(tmp_path / "does_not_exist")]) == 2
    assert "error:" in capsys.readouterr().err

    # .claude-plugin/plugin.json also auto-detects oss tier and matches dot-prefixed globs
    claude_plugin_repo = _init_git_repo(
        tmp_path / "claude_plugin_repo",
        {
            ".claude-plugin/plugin.json": '{"name": "demo"}\n',
            ".codex-plugin/plugin.json": '{"name": "demo"}\n',
        },
    )
    doc = pc.scaffold_charter(claude_plugin_repo)
    assert doc["tier"] == "oss"
    assert ".claude-plugin/**" in doc["load_bearing_paths"]
    assert ".codex-plugin/**" in doc["load_bearing_paths"]


def test_check_tasks_charter_and_back_pressure_states(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify check_tasks surfaces none, stop (awaiting limit reached), and invalid charter/back-pressure states."""
    ct = _load_module("check_tasks", CHECK_TASKS_SCRIPT)
    isolated_home = tmp_path / "home"
    isolated_home.mkdir()
    monkeypatch.setenv("HOME", str(isolated_home))
    monkeypatch.setenv("REAL_HOME", str(isolated_home))

    # 1. Absent charter -> tier=none | Back-Pressure: ok (0/3)
    no_charter_repo = _init_git_repo(tmp_path / "no_charter", {"README.md": "# Hi\n"})
    meta_none = ct.scan_repo(no_charter_repo)
    assert meta_none.charter_tier == "none"
    assert meta_none.back_pressure == {"status": "ok", "awaiting": 0, "limit": 3}
    assert "Charter: tier=none | Back-Pressure: ok (0/3)" in ct.render_single_repo(
        meta_none, use_color=False
    )

    # 2. Invalid charter -> tier=invalid | Back-Pressure: stop (0/0)
    bad_charter_repo = _init_git_repo(
        tmp_path / "bad_charter",
        {".agents/config/charter.json": '{"schema_version": 99, "tier": "oss"}\n'},
    )
    meta_bad = ct.scan_repo(bad_charter_repo)
    assert meta_bad.charter_tier == "invalid"
    assert meta_bad.back_pressure["status"] == "stop"
    assert "Charter: tier=invalid | Back-Pressure: stop (0/0)" in ct.render_single_repo(
        meta_bad, use_color=False
    )

    # 3. Strict client-production with awaiting epic at limit -> stop (1/1)
    strict_repo = _init_git_repo(
        tmp_path / "strict_repo",
        {
            ".agents/config/charter.json": json.dumps(
                {
                    "schema_version": 1,
                    "tier": "client-production",
                    "max_epics_awaiting_finish": 1,
                }
            )
            + "\n",
            ".devtool/GATE_LEDGER.md": (
                "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations / Notes | Approver |\n"
                "|---|---|---|---|---|---|---|\n"
                "| 2026-12-16T10:00:00Z | pending_epic | 4 | abc1234 | Gate 4 PASS | | dev |\n"
            ),
            ".devtool/epic/pending_epic/pending_epic.md": (
                "# Pending Epic\n- **Status**: In Progress\n"
            ),
        },
    )
    meta_stop = ct.scan_repo(strict_repo)
    assert meta_stop.charter_tier == "client-production"
    assert meta_stop.back_pressure == {"status": "stop", "awaiting": 1, "limit": 1}
    assert (
        "Charter: tier=client-production | Back-Pressure: stop (1/1)"
        in ct.render_single_repo(meta_stop, use_color=False)
    )

    # 4. Corrupt back_pressure_releases.jsonl -> ev.error non-empty -> charter_tier="invalid", status="stop"
    corrupt_bp_repo = _init_git_repo(
        tmp_path / "corrupt_bp_repo",
        {
            ".agents/config/charter.json": json.dumps(
                {"schema_version": 1, "tier": "oss"}
            )
            + "\n",
            ".devtool/state/back_pressure_releases.jsonl": "{corrupt\n",
        },
    )
    meta_err = ct.scan_repo(corrupt_bp_repo)
    assert meta_err.charter_tier == "invalid"
    assert meta_err.back_pressure["status"] == "stop"


def test_charter_init_ignores_gitignored_files_and_exits_one_on_charter_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """charter init excludes gitignored/untracked files in git repos so doctor reports 0 warnings, and exits 1 on CharterError."""
    pc = _load_module("project_charter", PROJECT_CHARTER_SCRIPT)
    doc_mod = _load_module("doctor", SCRIPTS_DIR / "doctor.py")

    isolated_home = tmp_path / "isolated_home"
    isolated_home.mkdir()
    repo = _init_git_repo(
        tmp_path / "gitignored_infra_repo",
        {
            ".gitignore": "infra/\n.venv/\n",
            "pyproject.toml": '[project]\nname = "demo"\nversion = "0.1.0"\n',
            ".agents/quality/python-quality.json": json.dumps(
                {"capabilities": {"lint": "ruff check ."}, "profiles": {"pr": ["lint"]}}
            )
            + "\n",
        },
    )
    # Create gitignored infra/main.tf, gitignored .venv/pyproject.toml, and untracked migrations/001.sql
    (repo / "infra").mkdir(parents=True, exist_ok=True)
    (repo / "infra" / "main.tf").write_text("terraform {}\n", encoding="utf-8")
    (repo / ".venv").mkdir(parents=True, exist_ok=True)
    (repo / ".venv" / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (repo / "migrations").mkdir(parents=True, exist_ok=True)
    (repo / "migrations" / "001.sql").write_text("SELECT 1;\n", encoding="utf-8")

    assert pc.main(["init", "--repo", str(repo)]) == 0
    capsys.readouterr()
    charter = pc.load_charter(repo)
    assert charter is not None
    assert "pyproject.toml" in charter.load_bearing_paths
    assert ".agents/quality/**" in charter.load_bearing_paths
    assert "infra/**" not in charter.load_bearing_paths
    assert "migrations/**" not in charter.load_bearing_paths

    # doctor.py reports 0 warnings right after charter init
    code, report = doc_mod.run_doctor(repo, base_ref="main", real_home=isolated_home)
    assert code == 0
    assert report["warned"] == 0
    assert report["checks"]["charter"]["status"] == "ok"
    assert report["checks"]["charter"]["warnings"] == []

    # Brand-new git init repo with zero commits falls back to --cached --others --exclude-standard
    empty_git = tmp_path / "brand_new_git"
    empty_git.mkdir()
    _git(empty_git, "init", "-q", "-b", "main")
    (empty_git / ".gitignore").write_text("infra/\n", encoding="utf-8")
    (empty_git / "pyproject.toml").write_text(
        '[project]\nname = "new"\n', encoding="utf-8"
    )
    (empty_git / "infra").mkdir(parents=True, exist_ok=True)
    (empty_git / "infra" / "main.tf").write_text("terraform {}\n", encoding="utf-8")
    new_doc = pc.scaffold_charter(empty_git)
    assert "pyproject.toml" in new_doc["load_bearing_paths"]
    assert "infra/**" not in new_doc["load_bearing_paths"]

    # Non-git walk prunes .venv, venv, .dart_tool, Pods, .mypy_cache, .ruff_cache, .pytest_cache
    non_git = tmp_path / "non_git_pruned"
    for rel in (
        ".venv/infra/a.tf",
        "venv/migrations/001.sql",
        ".dart_tool/pubspec.yaml",
        "Pods/Cargo.toml",
        ".mypy_cache/alembic.ini",
        ".ruff_cache/hooks.json",
        ".pytest_cache/plugin.json",
        "pyproject.toml",
    ):
        target = non_git / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("stub\n", encoding="utf-8")
    pruned_doc = pc.scaffold_charter(non_git)
    assert pruned_doc["load_bearing_paths"] == ["pyproject.toml"]

    # CharterError raised by scaffold_charter returns exit code 1 (distinct from CLI validation exit 2)
    def _boom(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise pc.CharterError("synthetic charter validation failure")

    monkeypatch.setattr(pc, "scaffold_charter", _boom)
    rc_err = pc.main(["init", "--repo", str(repo), "--force"])
    err_out = capsys.readouterr().err
    assert rc_err == 1
    assert "synthetic charter validation failure" in err_out

"""Integration and unit tests for observation log precedence, active duplicate-ID check, and locked next-id allocator.

Covers: KFHM-HP-03, KFHM-EC-02, KFHM-EC-03, KFHM-ST-01, KFHM-FR-01.
"""

from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = str(REPO_ROOT / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import observation_log_tools as obs_tools  # noqa: E402

OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"
RESUME_CONTEXT_SCRIPT = REPO_ROOT / "scripts" / "resume_context.py"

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


def _assert_raises_fnf(pattern: str, fn: Callable[[], object]) -> None:
    try:
        fn()
    except FileNotFoundError as exc:
        assert re.search(pattern, str(exc)), (
            f"FileNotFoundError {str(exc)!r} did not match {pattern!r}"
        )
        return
    raise AssertionError(f"Expected FileNotFoundError matching {pattern!r}")


def _make_valid_obs(
    obs_id: int,
    *,
    title: str = "Sample observation title",
    status: str = "open",
    obs_type: str = "open-source",
    skill_yaml: str = "[dev-implementation, dev-lifecycle]",
    siblings_checked: str = '"dev-lifecycle-core: dev-implementation, dev-lifecycle — shared"',
    area: str = "Observation tooling",
    obs_date: str = "2026-12-17",
    parked_until: str = "",
    resolved: str = "",
    resolution: str = "",
    body: str = "**Issue:** Sample issue.\n\n**Suggested improvement:** Fix it.\n\n**Principle:** Keep invariants mechanical.\n",
) -> str:
    pu_line = f"parked_until: {parked_until}" if parked_until else "parked_until:"
    res_date_line = f"resolved: {resolved}" if resolved else "resolved:"
    res_line = f"resolution: {resolution}" if resolution else "resolution:"
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: {title}\n"
        f"status: {status}\n"
        f"type: {obs_type}\n"
        f"skill: {skill_yaml}\n"
        "proposes_skill: []\n"
        f"siblings_checked: {siblings_checked}\n"
        f"area: {area}\n"
        f"date: {obs_date}\n"
        "session_context: KFHM integration test\n"
        f"{pu_line}\n"
        f"{res_date_line}\n"
        f"{res_line}\n"
        "---\n\n"
        f"{body}"
    )


def _clean_env(
    env_overrides: dict[str, str | None] | None = None,
) -> dict[str, str]:
    env = dict(os.environ)
    for var in _AMBIENT_GIT_VARS:
        env.pop(var, None)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.pop("D3NEXUS_OBS_LOG", None)
    env.pop("D3NEXUS_OBS_DIR", None)
    env.pop("VERIFY_SH_ACTIVE", None)
    if env_overrides:
        for key, value in env_overrides.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
    return env


def _init_git_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    env = _clean_env()
    subprocess.run(
        ["git", "init", "-q"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    (repo / "README.md").write_text("# temp repo\n", encoding="utf-8")
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=KFHM Test",
            "-c",
            "user.email=kfhm@example.com",
            "-c",
            "commit.gpgsign=false",
            "add",
            "README.md",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=KFHM Test",
            "-c",
            "user.email=kfhm@example.com",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "-m",
            "init",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return repo


def _run_obs(
    *args: str,
    cwd: Path,
    env_overrides: dict[str, str | None] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(OBS_TOOLS_SCRIPT), *args],
        cwd=cwd,
        env=_clean_env(env_overrides),
        capture_output=True,
        text=True,
        check=False,
    )


def test_kfhm_hp_03_obs_dir_precedence_and_next_id(tmp_path: Path) -> None:
    """[KFHM-HP-03] D3NEXUS_OBS_DIR overrides stale repo-local observation logs and next-id skips date-prefixed files."""
    repo = _init_git_repo(tmp_path / "repo")
    local_log = repo / "skill-observations" / "observation-log"
    local_log.mkdir(parents=True)
    (local_log / "0010-local-stale.md").write_text(
        _make_valid_obs(10, title="Local stale shared entry"),
        encoding="utf-8",
    )

    pinned_root = tmp_path / "pinned_shared"
    pinned_log = pinned_root / "observation-log"
    (pinned_log / "archive").mkdir(parents=True)
    (pinned_log / "0042-pinned-shared.md").write_text(
        _make_valid_obs(42, title="Pinned shared entry"),
        encoding="utf-8",
    )
    (pinned_log / "2026-11-25-date-named.md").write_text(
        "---\ndate: 2026-11-25\n---\nDate-named non-numeric file.\n",
        encoding="utf-8",
    )
    (pinned_log / "archive" / ".id-floor").write_text("41\n", encoding="utf-8")

    env_overrides: dict[str, str | None] = {"D3NEXUS_OBS_DIR": str(pinned_root)}
    search_proc = _run_obs("search", "shared", cwd=repo, env_overrides=env_overrides)
    assert search_proc.returncode == 0, search_proc.stderr
    assert "#0042 [open]" in search_proc.stdout
    assert "#0010" not in search_proc.stdout

    next_id_proc = _run_obs("next-id", cwd=repo, env_overrides=env_overrides)
    assert next_id_proc.returncode == 0, next_id_proc.stderr
    assert next_id_proc.stdout.strip() == "0043"
    assert (pinned_log / "archive" / ".id-floor").read_text(
        encoding="utf-8"
    ).strip() == "43"


def test_kfhm_ec_02_duplicate_active_ids_warned_archive_ignored(
    tmp_path: Path,
) -> None:
    """[KFHM-EC-02] Observation schema check warns on duplicate active IDs (exit 0) while ignoring archive/ duplicates."""
    log_dir = tmp_path / "observation-log"
    arch_dir = log_dir / "archive"
    arch_dir.mkdir(parents=True)

    first = log_dir / "2150-first-collision.md"
    second = log_dir / "2150-second-collision.md"
    first.write_text(_make_valid_obs(2150, title="First collision"), encoding="utf-8")
    second.write_text(_make_valid_obs(2150, title="Second collision"), encoding="utf-8")

    (arch_dir / "2122-old-a.md").write_text(
        _make_valid_obs(
            2122,
            title="Historical A",
            status="actioned",
            resolved="2026-11-01",
            resolution='"Archived A"',
        ),
        encoding="utf-8",
    )
    (arch_dir / "2122-old-b.md").write_text(
        _make_valid_obs(
            2122,
            title="Historical B",
            status="actioned",
            resolved="2026-11-02",
            resolution='"Archived B"',
        ),
        encoding="utf-8",
    )

    first_run = _run_obs("check", "--log-dir", str(log_dir), cwd=tmp_path)
    assert first_run.returncode == 0, first_run.stdout + first_run.stderr
    assert (
        "WARN duplicate observation id 2150: 2150-first-collision.md, 2150-second-collision.md"
        in first_run.stdout
    )
    assert "ok   checked 2 active observation files" in first_run.stdout

    second.unlink()
    second_run = _run_obs("check", "--log-dir", str(log_dir), cwd=tmp_path)
    assert second_run.returncode == 0, second_run.stdout + second_run.stderr
    assert "ok   checked 1 active observation files" in second_run.stdout
    assert "2122" not in second_run.stdout


def test_kfhm_ec_03_check_ignores_broken_obs_dir_and_fails_explicit_missing(
    tmp_path: Path,
) -> None:
    """[KFHM-EC-03] check skips with exit 0 in default repo mode even when D3NEXUS_OBS_DIR is broken, but exits 2 on missing explicit --log-dir or D3NEXUS_OBS_LOG."""
    repo = _init_git_repo(tmp_path / "repo")
    broken_obs_dir = tmp_path / "nonexistent_obs_workspace"
    missing_explicit = tmp_path / "missing_explicit"
    missing_env_log = tmp_path / "missing_env_log"

    default_proc = _run_obs(
        "check",
        cwd=repo,
        env_overrides={"D3NEXUS_OBS_DIR": str(broken_obs_dir)},
    )
    assert default_proc.returncode == 0, default_proc.stdout + default_proc.stderr
    assert "ok   observation-log not present (skipped)" in default_proc.stdout

    explicit_proc = _run_obs(
        "check",
        "--log-dir",
        str(missing_explicit),
        cwd=repo,
        env_overrides={"D3NEXUS_OBS_DIR": str(broken_obs_dir)},
    )
    assert explicit_proc.returncode == 2
    assert "not found" in explicit_proc.stderr.lower()
    assert "--log-dir" in explicit_proc.stderr

    env_log_proc = _run_obs(
        "check",
        cwd=repo,
        env_overrides={
            "D3NEXUS_OBS_DIR": str(broken_obs_dir),
            "D3NEXUS_OBS_LOG": str(missing_env_log),
        },
    )
    assert env_log_proc.returncode == 2
    assert "not found" in env_log_proc.stderr.lower()
    assert "D3NEXUS_OBS_LOG" in env_log_proc.stderr


def test_kfhm_st_01_concurrent_flock_next_id_and_close_serialization(
    tmp_path: Path,
) -> None:
    """[KFHM-ST-01] Concurrent allocate_next_id and close_observations serialize via fcntl.flock without floor regression or duplicate IDs."""
    log_dir = tmp_path / "observation-log"
    arch_dir = log_dir / "archive"
    arch_dir.mkdir(parents=True)
    (log_dir / "0150-closable.md").write_text(
        _make_valid_obs(150, title="Closable concurrent entry"),
        encoding="utf-8",
    )
    (log_dir / "0100-seed.md").write_text(
        _make_valid_obs(100, title="Seed observation entry"),
        encoding="utf-8",
    )
    floor_path = arch_dir / ".id-floor"
    floor_path.write_text("100\n", encoding="utf-8")

    lock_path = log_dir / ".obs.lock"
    locker_code = (
        "import fcntl, sys\n"
        "with open(sys.argv[1], 'a+', encoding='utf-8') as fh:\n"
        "    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)\n"
        "    print('LOCKED', flush=True)\n"
        "    sys.stdin.readline()\n"
        "    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)\n"
    )

    env = _clean_env()
    locker = subprocess.Popen(
        [sys.executable, "-c", locker_code, str(lock_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    close_proc: subprocess.Popen[str] | None = None
    next_id_procs: list[subprocess.Popen[str]] = []

    try:
        assert locker.stdout is not None
        assert locker.stdin is not None
        ready_line = locker.stdout.readline().strip()
        assert ready_line == "LOCKED", f"locker failed to acquire lock: {ready_line!r}"

        close_proc = subprocess.Popen(
            [
                sys.executable,
                str(OBS_TOOLS_SCRIPT),
                "close",
                "150",
                "--resolution",
                "Closed concurrently",
                "--log-dir",
                str(log_dir),
            ],
            cwd=tmp_path,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Wait until close has archived 0150 and reached the .obs.lock wait
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if (
                arch_dir / "0150-closable.md"
            ).is_file() or close_proc.poll() is not None:
                break
            time.sleep(0.02)

        assert (arch_dir / "0150-closable.md").is_file(), (
            "close never reached archive step"
        )
        assert close_proc.poll() is None, (
            "close bypassed .obs.lock while external lock was held"
        )
        assert floor_path.read_text(encoding="utf-8").strip() == "100"

        # Spawn 12 parallel next-id processes concurrently while releasing the external lock
        for _ in range(12):
            next_id_procs.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        str(OBS_TOOLS_SCRIPT),
                        "next-id",
                        "--log-dir",
                        str(log_dir),
                    ],
                    cwd=tmp_path,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )

        locker.stdin.write("UNLOCK\n")
        locker.stdin.flush()
        locker.stdin.close()
        locker_rc = locker.wait(timeout=10)
        assert locker_rc == 0

        close_out, close_err = close_proc.communicate(timeout=30)
        assert close_proc.returncode == 0, f"close failed: {close_out} {close_err}"

        issued_tokens: list[str] = []
        for idx, proc in enumerate(next_id_procs):
            out, err = proc.communicate(timeout=30)
            assert proc.returncode == 0, f"next-id #{idx} failed: {out} {err}"
            issued_tokens.append(out.strip())

        sorted_tokens = sorted(issued_tokens)
        assert len(sorted_tokens) == 12
        assert len(set(sorted_tokens)) == 12
        assert all(len(tok) == 4 and tok.isdigit() for tok in sorted_tokens)
        assert sorted_tokens[0] >= "0151"
        assert sorted_tokens == [f"{n:04d}" for n in range(151, 163)]
        assert floor_path.read_text(encoding="utf-8").strip() == "162"
    finally:
        for p in [close_proc, *next_id_procs, locker]:
            if p is not None and p.poll() is None:
                p.kill()
                p.wait(timeout=5)


def test_kfhm_fr_01_missing_obs_dir_fails_exit_2_without_phantoms(
    tmp_path: Path,
) -> None:
    """[KFHM-FR-01] obs-search, obs-close, and obs-next-id fail exit 2 with distinct diagnostics and zero phantom dirs."""
    repo = _init_git_repo(tmp_path / "repo")
    local_log = repo / "skill-observations" / "observation-log"
    local_log.mkdir(parents=True)
    local_obs = local_log / "0001-local.md"
    local_obs.write_text(
        _make_valid_obs(1, title="Local fallback canary"),
        encoding="utf-8",
    )

    path_a = tmp_path / "missing_root"
    path_b = tmp_path / "root_without_child"
    path_b.mkdir()

    invocations: tuple[list[str], ...] = (
        ["obs-search", "local"],
        ["obs-close", "1", "--resolution", "Should never mutate local"],
        ["obs-next-id"],
    )

    for subcmd_args in invocations:
        proc_a = _run_obs(
            *subcmd_args,
            cwd=repo,
            env_overrides={"D3NEXUS_OBS_DIR": str(path_a)},
        )
        assert proc_a.returncode == 2, f"{subcmd_args} path A: {proc_a.stderr}"
        assert "invalid D3NEXUS_OBS_DIR (root directory not found)" in proc_a.stderr
        assert "#0001" not in proc_a.stdout
        assert not path_a.exists()
        assert local_obs.is_file()

        proc_b = _run_obs(
            *subcmd_args,
            cwd=repo,
            env_overrides={"D3NEXUS_OBS_DIR": str(path_b)},
        )
        assert proc_b.returncode == 2, f"{subcmd_args} path B: {proc_b.stderr}"
        assert (
            "invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)"
            in proc_b.stderr
        )
        assert "#0001" not in proc_b.stdout
        assert not (path_b / "observation-log").exists()
        assert local_obs.is_file()


def test_resolve_and_validate_log_dir_precedence_and_diagnostics(
    tmp_path: Path,
) -> None:
    """Direct unit verification of _resolve_log_dir_with_source and validate_resolved_log_dir branches."""
    repo = _init_git_repo(tmp_path / "repo")
    repo_log = repo / "skill-observations" / "observation-log"
    repo_log.mkdir(parents=True)
    env_log = tmp_path / "env_obs_log"
    obs_dir_root = tmp_path / "obs_dir_root"
    explicit_dir = tmp_path / "explicit_dir"
    empty_repo = _init_git_repo(tmp_path / "empty_repo")
    non_git = tmp_path / "non_git_dir"
    non_git.mkdir()

    clean_base = _clean_env()

    with mock.patch.dict(
        os.environ,
        {
            **clean_base,
            "D3NEXUS_OBS_LOG": str(env_log),
            "D3NEXUS_OBS_DIR": str(obs_dir_root),
        },
        clear=True,
    ):
        # 1. Explicit wins over everything
        assert obs_tools._resolve_log_dir_with_source(
            explicit_dir, cwd=repo, allow_pinned_fallback=True
        ) == (explicit_dir, "explicit")
        assert obs_tools.resolve_log_dir(explicit_dir, cwd=repo) == explicit_dir

        # 2. D3NEXUS_OBS_LOG wins over D3NEXUS_OBS_DIR and repo-local
        assert obs_tools._resolve_log_dir_with_source(
            None, cwd=repo, allow_pinned_fallback=True
        ) == (env_log, "env_obs_log")

    with mock.patch.dict(
        os.environ,
        {**clean_base, "D3NEXUS_OBS_DIR": str(obs_dir_root)},
        clear=True,
    ):
        # 3. D3NEXUS_OBS_DIR wins over repo-local when allow_pinned_fallback=True
        assert obs_tools._resolve_log_dir_with_source(
            None, cwd=repo, allow_pinned_fallback=True
        ) == (obs_dir_root / "observation-log", "env_obs_dir")

        # 4. D3NEXUS_OBS_DIR ignored when allow_pinned_fallback=False -> repo_local
        assert obs_tools._resolve_log_dir_with_source(
            None, cwd=repo, allow_pinned_fallback=False
        ) == (repo_log.resolve(), "repo_local")

        # Source inference for resume_context.py --close-obs (source=None)
        _assert_raises_fnf(
            r"invalid D3NEXUS_OBS_DIR \(root directory not found\)",
            lambda: obs_tools.validate_resolved_log_dir(
                obs_dir_root / "observation-log"
            ),
        )
        obs_dir_root.mkdir()
        _assert_raises_fnf(
            r"invalid D3NEXUS_OBS_DIR \(missing 'observation-log/' subdirectory\)",
            lambda: obs_tools.validate_resolved_log_dir(
                obs_dir_root / "observation-log"
            ),
        )

    with mock.patch.dict(os.environ, clean_base, clear=True):
        # 5. Without env overrides: repo_local when present; pinned_default when absent
        assert obs_tools._resolve_log_dir_with_source(
            None, cwd=repo, allow_pinned_fallback=True
        ) == (repo_log.resolve(), "repo_local")

        pinned_path, pinned_source = obs_tools._resolve_log_dir_with_source(
            None, cwd=empty_repo, allow_pinned_fallback=True
        )
        assert pinned_source == "pinned_default"
        assert pinned_path is not None

        assert obs_tools._resolve_log_dir_with_source(
            None, cwd=non_git, allow_pinned_fallback=False
        ) == (None, "none")

        # validate_resolved_log_dir error branches
        _assert_raises_fnf(
            "could not be resolved",
            lambda: obs_tools.validate_resolved_log_dir(None),
        )
        assert obs_tools.validate_resolved_log_dir(repo_log) == repo_log
        _assert_raises_fnf(
            r"\(--log-dir\)",
            lambda: obs_tools.validate_resolved_log_dir(
                explicit_dir, source="explicit"
            ),
        )
        _assert_raises_fnf(
            r"\(D3NEXUS_OBS_LOG\)",
            lambda: obs_tools.validate_resolved_log_dir(env_log, source="env_obs_log"),
        )
        _assert_raises_fnf(
            "Observation log directory not found:",
            lambda: obs_tools.validate_resolved_log_dir(
                tmp_path / "other_missing", source="repo_local"
            ),
        )

    # When D3NEXUS_OBS_LOG is set to a different path, source=None does not misclassify as env_obs_dir
    with mock.patch.dict(
        os.environ,
        {
            **clean_base,
            "D3NEXUS_OBS_LOG": str(env_log),
            "D3NEXUS_OBS_DIR": str(obs_dir_root),
        },
        clear=True,
    ):
        _assert_raises_fnf(
            "Observation log directory not found:",
            lambda: obs_tools.validate_resolved_log_dir(
                obs_dir_root / "observation-log"
            ),
        )


def test_allocate_next_id_handles_empty_archive_vi_mirror_and_corrupt_floor(
    tmp_path: Path,
) -> None:
    """allocate_next_id creates only archive/, skips date-prefixed and .vi.md files, and handles non-digit floors."""
    missing = tmp_path / "never_created" / "observation-log"
    _assert_raises_fnf(
        "Observation log directory not found:",
        lambda: obs_tools.allocate_next_id(missing),
    )
    assert not missing.parent.exists()

    log_dir = tmp_path / "observation-log"
    log_dir.mkdir()

    # Empty log_dir without archive/ -> creates archive/, returns 1
    first_id = obs_tools.allocate_next_id(log_dir)
    assert first_id == 1
    floor_path = log_dir / "archive" / ".id-floor"
    assert floor_path.read_text(encoding="utf-8") == "1\n"

    # Populate archive, date-prefixed, .vi.md, legacy archive, and non-digit floor
    (log_dir / "2026-12-17-date-prefixed.md").write_text("---\n---\n", encoding="utf-8")
    (log_dir / "0099-vietnamese.vi.md").write_text(
        "---\nid: 99\n---\n", encoding="utf-8"
    )
    (log_dir / "archive" / "log-2026-11-25.md").write_text("legacy\n", encoding="utf-8")
    (log_dir / "archive" / "0005-archived.md").write_text(
        _make_valid_obs(
            5,
            status="actioned",
            resolved="2026-12-01",
            resolution='"Done"',
        ),
        encoding="utf-8",
    )
    floor_path.write_text("not-a-number\n", encoding="utf-8")

    second_id = obs_tools.allocate_next_id(log_dir)
    assert second_id == 6
    assert floor_path.read_text(encoding="utf-8") == "6\n"


def test_duplicate_active_id_falls_back_to_filename_and_ignores_date_named(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """check_observation_log warns on duplicate IDs even when one colliding file lacks frontmatter or has non-positive id."""
    assert obs_tools.check_observation_log(None) == (0, [])

    log_dir = tmp_path / "observation-log"
    log_dir.mkdir()
    (log_dir / "0077-valid.md").write_text(
        _make_valid_obs(77, title="Valid 77"),
        encoding="utf-8",
    )
    (log_dir / "0077-missing-frontmatter.md").write_text(
        "# No frontmatter\n",
        encoding="utf-8",
    )
    (log_dir / "0077-zero-id.md").write_text(
        _make_valid_obs(0, title="Zero ID fallback to filename"),
        encoding="utf-8",
    )
    (log_dir / "2026-12-17-date-only.md").write_text(
        "# Date named\n",
        encoding="utf-8",
    )

    rc, errors = obs_tools.check_observation_log(log_dir)
    assert rc == 1
    assert not any("duplicate observation id" in err for err in errors)
    assert (
        "WARN duplicate observation id 0077: 0077-missing-frontmatter.md, 0077-valid.md, 0077-zero-id.md"
        in capsys.readouterr().out
    )


def test_resume_context_close_obs_surfaces_invalid_obs_dir_and_exits_2(
    tmp_path: Path,
) -> None:
    """resume_context.py --close-obs calling close_observations without source reports invalid D3NEXUS_OBS_DIR and exits 2."""
    repo = _init_git_repo(tmp_path / "repo")
    local_log = repo / "skill-observations" / "observation-log"
    local_log.mkdir(parents=True)
    local_obs = local_log / "0001-local.md"
    local_obs.write_text(
        _make_valid_obs(1, title="Local untouched item"),
        encoding="utf-8",
    )

    missing_root = tmp_path / "missing_obs_root"
    root_no_child = tmp_path / "obs_root_no_child"
    root_no_child.mkdir()

    proc_missing = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_SCRIPT),
            "--close-obs",
            "1",
            "--obs-resolution",
            "Must fail on missing D3NEXUS_OBS_DIR",
        ],
        cwd=repo,
        env=_clean_env({"D3NEXUS_OBS_DIR": str(missing_root)}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_missing.returncode == 2
    assert "invalid D3NEXUS_OBS_DIR (root directory not found)" in proc_missing.stderr
    assert local_obs.is_file()

    proc_no_child = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_SCRIPT),
            "--close-obs",
            "1",
            "--obs-resolution",
            "Must fail on missing observation-log/",
        ],
        cwd=repo,
        env=_clean_env({"D3NEXUS_OBS_DIR": str(root_no_child)}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_no_child.returncode == 2
    assert (
        "invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)"
        in proc_no_child.stderr
    )
    assert local_obs.is_file()

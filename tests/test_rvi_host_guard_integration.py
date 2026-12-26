"""Task 01 of reviewer_isolation: tests do not read the keychain, the agent pool or the profiles of the host.

Covers BDD Scenarios:
- RVI-HP-01: the two tests that called the keychain tool bring their own stand-in
- RVI-EC-01: the refresh-session tests pass on a host without profiles
- RVI-ST-01: the dashboard tests do not depend on the agent pool of the host
- RVI-AR-01: no script of the kit goes around the guard
- RVI-FR-01: a pytest test that calls the keychain tool fails
- RVI-FR-02: a unittest suite that calls the keychain tool fails in verify.sh
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

import rvi_support

GUARD_DIR = rvi_support.KIT / "tests" / "host_guard"
VERIFY_SH = rvi_support.KIT / "scripts" / "verify.sh"
AUDIT_SUITE = "skills/audit-account-block/resources/scripts/test_audit_account_block.py"
REFRESH_SUITE = "skills/refresh-session/resources/scripts/test_refresh_session.py"
POOL_SUITE = "tests/test_tdp_pool_quota_sync.py"
DASHBOARD_SUITE = "tests/test_fpg_dashboard_sync.py"
SHELL_SHEBANG = re.compile(
    rb"^#!\s*\S*(?:/env\s+)?(?:ba|z)?sh\b|^#!\s*\S*(?:/env\s+)?python"
)
PASSED = re.compile(r"(\d+) passed")


def _guarded_environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """The `rvi_support` environment with the guard first on `PATH` and a log that the guard fills."""
    path = os.pathsep.join([str(GUARD_DIR), os.environ.get("PATH", "")])
    return rvi_support.environment(
        tmp_path,
        PATH=path,
        D3NEXUS_HOST_GUARD_LOG=str(tmp_path / "guard.log"),
        PYTHONDONTWRITEBYTECODE="1",
        **overrides,
    )


def _pytest(
    tmp_path: Path, env: dict[str, str], suite: str, label: str
) -> subprocess.CompletedProcess[str]:
    """Run one pytest file of the kit in a process of its own, below `tmp_path`."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(tmp_path / f"basetemp-{label}"),
            suite,
        ],
        cwd=rvi_support.KIT,
        capture_output=True,
        text=True,
        env=env,
        timeout=240,
    )


def _exhausted_pool(home: Path) -> None:
    """Write an agent pool with invented profiles that are all out of quota into `home/.d3nexus`."""
    folder = home / ".d3nexus"
    folder.mkdir(parents=True)
    pool = [
        {"profile": name, "priority": rank, "max_concurrent": 1}
        for rank, name in enumerate(("rvi-first", "rvi-second"), start=1)
    ]
    (folder / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": pool}), encoding="utf-8"
    )
    until = "2999-01-01T00:00:00Z"
    profiles = {
        entry["profile"]: {
            "leases": [],
            "exhausted_until": until,
            "exhausted_checked_at": "2026-12-25T00:00:00Z",
            "exhausted_reason": "5h",
        }
        for entry in pool
    }
    (folder / "agy_profile_leases.json").write_text(
        json.dumps({"schema_version": 1, "profiles": profiles}), encoding="utf-8"
    )


def test_rvi_hp_01_the_two_tests_that_called_the_keychain_tool_bring_their_own_stand_in(
    tmp_path: Path,
) -> None:
    """[RVI-HP-01] [Tier C - Integration] the two tests that called the keychain tool bring their own stand-in."""
    env = _guarded_environment(tmp_path)

    pooled = _pytest(tmp_path, env, POOL_SUITE, "pool")
    audited = subprocess.run(
        [sys.executable, AUDIT_SUITE],
        cwd=rvi_support.KIT,
        capture_output=True,
        text=True,
        env=env,
        timeout=240,
    )

    assert pooled.returncode == 0, pooled.stdout[-2000:] + pooled.stderr[-2000:]
    assert audited.returncode == 0, audited.stdout[-2000:] + audited.stderr[-2000:]
    assert not Path(env["D3NEXUS_HOST_GUARD_LOG"]).exists()


def test_rvi_ec_01_the_refresh_session_tests_pass_on_a_host_without_profiles(
    tmp_path: Path,
) -> None:
    """[RVI-EC-01] [Tier C - Integration] the refresh-session tests pass on a host without profiles."""
    empty = tmp_path / "empty_home"
    empty.mkdir()
    env = _guarded_environment(tmp_path, HOME=str(empty), REAL_HOME=str(empty))

    proc = subprocess.run(
        [sys.executable, str(rvi_support.KIT / REFRESH_SUITE)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=env,
        timeout=240,
    )

    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert "Ran 48 tests" in proc.stderr
    assert re.search(r"^OK\b", proc.stderr, re.MULTILINE)
    assert list(empty.iterdir()) == []
    assert not Path(env["D3NEXUS_HOST_GUARD_LOG"]).exists()


def test_rvi_st_01_the_dashboard_tests_do_not_depend_on_the_agent_pool_of_the_host(
    tmp_path: Path,
) -> None:
    """[RVI-ST-01] [Tier C - Integration] the dashboard tests do not depend on the agent pool of the host."""
    homes = {
        "empty": tmp_path / "outer_empty",
        "exhausted": tmp_path / "outer_exhausted",
    }
    homes["empty"].mkdir()
    homes["exhausted"].mkdir()
    _exhausted_pool(homes["exhausted"])
    passed: dict[tuple[str, str], str] = {}

    for kind, home in homes.items():
        env = _guarded_environment(tmp_path, HOME=str(home), REAL_HOME=str(home))
        for suite in (DASHBOARD_SUITE, POOL_SUITE):
            proc = _pytest(tmp_path, env, suite, f"{kind}-{Path(suite).stem}")
            assert proc.returncode == 0, (kind, suite, proc.stdout[-2000:])
            match = PASSED.search(proc.stdout)
            assert match, (kind, suite, proc.stdout[-500:])
            passed[(kind, suite)] = match.group(1)

    for suite in (DASHBOARD_SUITE, POOL_SUITE):
        assert passed[("empty", suite)] == passed[("exhausted", suite)], suite


def _is_test_file(path: str) -> bool:
    """A test module, or a file below a `tests` folder."""
    parts = path.split("/")
    name = parts[-1]
    return (
        "tests" in parts[:-1] or name.startswith("test_") or name.endswith("_test.py")
    )


def _is_python_or_shell(path: Path) -> bool:
    """A tracked `.py` or `.sh` file, or a file whose first line is a shebang of Python or of a shell."""
    if path.suffix in (".py", ".sh"):
        return True
    if path.suffix or not path.is_file():
        return False
    with path.open("rb") as handle:
        return bool(SHELL_SHEBANG.match(handle.read(128)))


def test_rvi_ar_01_no_script_of_the_kit_goes_around_the_guard(tmp_path: Path) -> None:
    """[RVI-AR-01] [Tier C - Integration] no script of the kit goes around the guard."""
    tracked = subprocess.run(
        ["git", "ls-files", "--", "scripts", "skills", "bin"],
        cwd=rvi_support.KIT,
        capture_output=True,
        text=True,
        check=True,
        env=rvi_support.environment(tmp_path),
    ).stdout.splitlines()
    scripts = [
        name
        for name in tracked
        if not _is_test_file(name) and _is_python_or_shell(rvi_support.KIT / name)
    ]

    assert len(scripts) > 50, "the search found too few files to mean anything"
    named = [
        name
        for name in scripts
        if "/usr/bin/security"
        in (rvi_support.KIT / name).read_text(encoding="utf-8", errors="replace")
    ]
    assert named == []


CALLS = """\
import builtins
import os
import pathlib
import subprocess


def _refuse(*args, **kwargs):
    raise AssertionError("a file function of Python was called")


def test_calls_the_keychain_tool():
    subprocess.run(
        ["security", "find-generic-password", "-w", "secret-value"],
        capture_output=True,
    )


def test_replaces_the_file_functions_and_calls_nothing(monkeypatch):
    monkeypatch.setattr(builtins, "open", _refuse)
    monkeypatch.setattr(os, "open", _refuse)
    monkeypatch.setattr(pathlib.Path, "open", _refuse)
    monkeypatch.setattr(pathlib.Path, "read_text", _refuse)
"""


def test_rvi_fr_01_a_pytest_test_that_calls_the_keychain_tool_fails(
    tmp_path: Path,
) -> None:
    """[RVI-FR-01] [Tier C - Integration] a pytest test that calls the keychain tool fails."""
    root = tmp_path / "copy"
    (root / "tests").mkdir(parents=True)
    shutil.copy2(
        rvi_support.KIT / "tests" / "conftest.py", root / "tests" / "conftest.py"
    )
    shutil.copytree(GUARD_DIR, root / "tests" / "host_guard")
    (root / "tests" / "test_calls.py").write_text(CALLS, encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-rA",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(tmp_path / "basetemp"),
            "tests/test_calls.py",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        env=rvi_support.environment(tmp_path, PYTHONDONTWRITEBYTECODE="1"),
        timeout=120,
    )

    output = proc.stdout + proc.stderr
    assert re.search(
        r"^ERROR tests/test_calls\.py::test_calls_the_keychain_tool\b",
        output,
        re.MULTILINE,
    )
    assert re.search(
        r"^PASSED tests/test_calls\.py::test_replaces_the_file_functions",
        output,
        re.MULTILINE,
    )
    assert "1 error" in output, output[-2000:]
    assert (
        "the test called the keychain tool of the host: security find-generic-password"
        in output
    )
    assert "secret-value" not in output


def _suite_program(verify_text: str) -> str:
    """The imports, the guard set-up and `run_suite` of the inline program of verify.sh, as one program."""
    programs = re.findall(r"<<'PY'[^\n]*\n(.*?)\nPY\n", verify_text, re.DOTALL)
    program = next(text for text in programs if "def run_suite(" in text)
    body = ast.parse(program).body
    start = next(
        index + 1
        for index, node in enumerate(body)
        if isinstance(node, ast.Assign)
        and any(
            isinstance(t, ast.Name) and t.id == "serial_suites" for t in node.targets
        )
    )
    end = next(
        index
        for index, node in enumerate(body)
        if isinstance(node, ast.FunctionDef) and node.name == "run_suite"
    )
    chosen = [n for n in body if isinstance(n, (ast.Import, ast.ImportFrom))]
    chosen += body[start : end + 1]
    return "\n".join(str(ast.get_source_segment(program, node)) for node in chosen)


UNITTEST_SUITE = """\
import subprocess
import unittest


class CallsTheTool(unittest.TestCase):
    def test_calls_and_ignores_the_result(self):
        subprocess.run(["security", "find-generic-password"], capture_output=True)
        self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
"""

QUIET_SUITE = UNITTEST_SUITE.replace(
    'subprocess.run(["security", "find-generic-password"], capture_output=True)', "pass"
)


def _run_one_suite(tmp_path: Path, kit: Path, name: str) -> list[object]:
    """Run `run_suite` of verify.sh with a list of the one `unittest` suite `name` in `kit`; return its seven fields."""
    suites = [("11", "unittest", name, 1, False)]
    driver = (
        _suite_program(VERIFY_SH.read_text(encoding="utf-8"))
        + f"\nimport json\nsuites = {suites!r}\n"
        + "print(json.dumps([list(run_suite(item)) for item in enumerate(suites)][0]))\n"
    )
    # A decoy first on PATH keeps a missing guard from reaching the real tool; the guard of run_suite goes before it.
    decoy = rvi_support.stub(tmp_path / "decoy", "security", "exit 44")
    env = rvi_support.environment(
        tmp_path,
        PATH=os.pathsep.join([str(decoy.parent), os.environ.get("PATH", "")]),
        TMPDIR=str(tmp_path / "tmp"),
        PYTHONDONTWRITEBYTECODE="1",
    )
    env.pop("D3NEXUS_HOST_GUARD_LOG", None)
    proc = subprocess.run(
        [sys.executable, "-c", driver],
        cwd=kit,
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    result: list[object] = json.loads(proc.stdout.strip().splitlines()[-1])
    return result


def test_rvi_fr_02_a_unittest_suite_that_calls_the_keychain_tool_fails_in_verify_sh(
    tmp_path: Path,
) -> None:
    """[RVI-FR-02] [Tier C - Integration] a unittest suite that calls the keychain tool fails in verify.sh."""
    kit = tmp_path / "kit"
    kit.mkdir()
    (tmp_path / "tmp").mkdir()
    shutil.copytree(GUARD_DIR, kit / "tests" / "host_guard")
    (kit / "test_calls_the_tool.py").write_text(UNITTEST_SUITE, encoding="utf-8")
    (kit / "test_calls_nothing.py").write_text(QUIET_SUITE, encoding="utf-8")

    calling = _run_one_suite(tmp_path, kit, "test_calls_the_tool.py")
    quiet = _run_one_suite(tmp_path, kit, "test_calls_nothing.py")

    assert len(calling) == 7
    assert calling[3] == 1, calling
    assert "OK" in str(calling[6])
    assert "the suite called the keychain tool of the host" in str(calling[6])
    assert "security find-generic-password" in str(calling[6])
    assert quiet[3] == 0
    assert "host guard" not in str(quiet[6])
    assert list((tmp_path / "tmp").glob("d3nexus-host-guard-*")) == []


def test_the_git_helper_of_the_tests_ignores_the_signing_settings_of_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A home that signs commits and tags, with a signing program that does not exist, does not reach `rvi_support.git`."""
    home = tmp_path / "signing_home"
    home.mkdir()
    (home / ".gitconfig").write_text(
        "[commit]\n\tgpgsign = true\n[tag]\n\tgpgsign = true\n"
        "[gpg]\n\tprogram = /nonexistent/gpg\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    repo = rvi_support.repository(tmp_path)

    rvi_support.git(repo, "tag", "-a", "v1", "-m", "[RVI] tag")

    assert rvi_support.git(repo, "tag", "--list") == "v1"

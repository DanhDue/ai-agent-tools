"""Integration tests for the `d3nexus keychain-rotate` command.

Covers BDD scenarios:
- AEH-HP-02
- AEH-EC-02
- AEH-ST-02
- AEH-AR-02
- AEH-FR-02
"""

from __future__ import annotations

from collections.abc import Callable
import errno
import importlib
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import os
from pathlib import Path
import stat
import subprocess
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
PASS_FILE_REL = Path(".d3nexus") / "keychain_pass"
OLD_SECRET = "old-pass"
NEW_SECRET = "new-pass"
OTHER_SECRET = "other-pass"
SET_SUB = "set-keychain-password"
UNLOCK_SUB = "unlock-keychain"


class SecurityRecorder:
    """Stand-in for `subprocess.run` that records each command and answers by sub-command and keychain."""

    def __init__(self, decide: Callable[[str, str], int]) -> None:
        self.commands: list[list[str]] = []
        self.decide = decide

    def __call__(
        self, cmd: list[str], **_kwargs: Any
    ) -> subprocess.CompletedProcess[bytes]:
        self.commands.append(list(cmd))
        return subprocess.CompletedProcess(cmd, self.decide(cmd[1], cmd[-1]), b"", b"")


@pytest.fixture(autouse=True)
def aeh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a temporary folder and take the current password from the file."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("AGY_KEYCHAIN_PASS", raising=False)
    monkeypatch.syspath_prepend(str(SCRIPTS_DIR))
    return home


def load_rotate() -> Any:
    """Import the module under test; a missing module fails the calling test, not the collection."""
    keychain_secret = importlib.import_module("keychain_secret")
    keychain_secret._reset_warnings()
    return importlib.import_module("keychain_rotate")


def keychain_path(home: Path, name: str) -> Path:
    return (
        home
        / "antigravity_homes"
        / name
        / "Library"
        / "Keychains"
        / f"{name}.keychain-db"
    )


def make_keychains(home: Path, names: list[str]) -> list[str]:
    """Create one regular keychain file per name and return the paths in the given order."""
    paths = []
    for name in names:
        path = keychain_path(home, name)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"keychain")
        paths.append(str(path))
    return paths


def write_pass_file(home: Path, text: str) -> Path:
    path = home / PASS_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def prompts(*values: str) -> Callable[[str], str]:
    """Prompt replacement that returns the values in order and fails the test on one call too many."""
    remaining = list(values)

    def fake(_label: str) -> str:
        assert remaining, (
            "prompt_password was called more often than the scenario allows"
        )
        return remaining.pop(0)

    return fake


def no_prompt(_label: str) -> str:
    raise AssertionError("prompt_password must not be called in this scenario")


def keychain_name(path: str) -> str:
    return Path(path).stem


def test_aeh_hp_02_apply_rotates_every_keychain_then_replaces_the_file(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-HP-02] [Tier C - Integration] keychain-rotate --apply changes every profile keychain and then replaces the password file."""
    rotate = load_rotate()
    paths = make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    recorder = SecurityRecorder(lambda _sub, _path: 0)
    monkeypatch.setattr(subprocess, "run", recorder)

    code = rotate.main(["--apply"])

    out, err = capsys.readouterr()
    assert code == 0
    assert len(recorder.commands) == 3
    for cmd in recorder.commands:
        assert SET_SUB in cmd
        assert cmd[cmd.index("-o") + 1] == OLD_SECRET
        assert cmd[cmd.index("-p") + 1] == NEW_SECRET
    assert sorted(cmd[-1] for cmd in recorder.commands) == sorted(paths)
    lines = out.splitlines()
    assert "rotated=3 already=0 failed=0" in lines
    assert any(line.startswith("updated ") for line in lines)
    assert pass_file.read_text(encoding="utf-8") == NEW_SECRET + "\n"
    assert stat.S_IMODE(pass_file.stat().st_mode) == 0o600
    assert [entry.name for entry in pass_file.parent.iterdir()] == [pass_file.name]
    for secret in (OLD_SECRET, NEW_SECRET):
        assert secret not in out
        assert secret not in err


def test_aeh_ec_02_dry_run_counts_regular_keychain_files_only(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-EC-02] [Tier C - Integration] keychain-rotate without --apply counts regular keychain files only and changes nothing."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b"])
    target = aeh_home / "elsewhere.keychain-db"
    target.write_bytes(b"keychain")
    linked = keychain_path(aeh_home, "prof_c")
    linked.parent.mkdir(parents=True)
    linked.symlink_to(target)
    keychain_path(aeh_home, "prof_d").mkdir(parents=True)
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", no_prompt)
    recorder = SecurityRecorder(lambda _sub, _path: 0)
    monkeypatch.setattr(subprocess, "run", recorder)

    code = rotate.main([])

    out, _err = capsys.readouterr()
    assert code == 0
    assert (
        "would rotate 2 profile keychains (dry run; pass --apply to change them)"
        in out.splitlines()
    )
    assert recorder.commands == []
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"


def test_aeh_st_02_half_way_rotation_keeps_the_file_and_a_second_run_completes_it(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-ST-02] [Tier C - Integration] a rotation that stops half-way keeps the file and a second run completes it."""
    rotate = load_rotate()
    paths = make_keychains(aeh_home, ["prof_a", "prof_b"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(
        rotate,
        "prompt_password",
        prompts(NEW_SECRET, NEW_SECRET, NEW_SECRET, NEW_SECRET),
    )

    def first_run(sub: str, path: str) -> int:
        return 0 if sub == SET_SUB and keychain_name(path) == "prof_a" else 1

    def second_run(sub: str, path: str) -> int:
        if sub == UNLOCK_SUB:
            return 0
        return 0 if keychain_name(path) == "prof_b" else 1

    recorder = SecurityRecorder(first_run)
    monkeypatch.setattr(subprocess, "run", recorder)

    first_code = rotate.main(["--apply"])

    first_out, first_err = capsys.readouterr()
    assert first_code == 1
    first_lines = first_out.splitlines()
    assert "rotated=1 already=0 failed=1" in first_lines
    assert any(line.startswith("kept ") for line in first_lines)
    assert not any(line.startswith("updated ") for line in first_lines)
    assert [(cmd[1], keychain_name(cmd[-1])) for cmd in recorder.commands] == [
        (SET_SUB, "prof_a"),
        (SET_SUB, "prof_b"),
        (UNLOCK_SUB, "prof_b"),
    ]
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"

    recorder.commands.clear()
    recorder.decide = second_run

    second_code = rotate.main(["--apply"])

    second_out, second_err = capsys.readouterr()
    assert second_code == 0
    assert "rotated=1 already=1 failed=0" in second_out.splitlines()
    assert [(cmd[1], keychain_name(cmd[-1])) for cmd in recorder.commands] == [
        (SET_SUB, "prof_a"),
        (UNLOCK_SUB, "prof_a"),
        (SET_SUB, "prof_b"),
    ]
    unlock = recorder.commands[1]
    assert unlock == ["security", UNLOCK_SUB, "-p", NEW_SECRET, paths[0]]
    assert pass_file.read_text(encoding="utf-8") == NEW_SECRET + "\n"
    for text in (first_out, first_err, second_out, second_err):
        assert OLD_SECRET not in text
        assert NEW_SECRET not in text


def test_aeh_ar_02_command_is_registered_and_temporary_file_is_created_private(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-AR-02] [Tier C - Integration] the rotation command is registered and creates its temporary file private before it writes."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    recorder = SecurityRecorder(lambda _sub, _path: 0)
    monkeypatch.setattr(subprocess, "run", recorder)
    open_calls: list[tuple[str, int, int]] = []
    real_open = os.open

    def spy_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        mode = args[0] if args else kwargs.get("mode", 0o777)
        open_calls.append((os.fspath(path), flags, mode))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy_open)

    loader = SourceFileLoader("d3nexus_cli_aeh", str(D3NEXUS_BIN))
    spec = spec_from_loader("d3nexus_cli_aeh", loader)
    assert spec is not None
    cli_mod = module_from_spec(spec)
    loader.exec_module(cli_mod)
    subcommands: dict[str, str] = dict(cli_mod.SUBCOMMANDS)

    code = rotate.main(["--apply", "--verbose"])

    out, err = capsys.readouterr()
    assert subcommands["keychain-rotate"] == "scripts/keychain_rotate.py"
    keys = list(subcommands)
    assert keys == sorted(keys)
    assert code == 0
    creating = [
        call
        for call in open_calls
        if f"{os.sep}.d3nexus{os.sep}" in call[0] and call[1] & os.O_CREAT
    ]
    assert creating, "no file was created under .d3nexus through os.open"
    assert all(mode == 0o600 for _path, _flags, mode in creating)
    lines = out.splitlines()
    for name in ("prof_a", "prof_b", "prof_c"):
        assert f"rotated {name}.keychain-db" in lines
    for secret in (OLD_SECRET, NEW_SECRET):
        assert secret not in out
        assert secret not in err


def test_aeh_fr_02_refuses_a_missing_current_password_and_three_bad_new_passwords(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[AEH-FR-02] [Tier C - Integration] keychain-rotate refuses a missing current password and three kinds of bad new password."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b"])
    pass_file = aeh_home / PASS_FILE_REL
    recorder = SecurityRecorder(lambda _sub, _path: 0)
    monkeypatch.setattr(subprocess, "run", recorder)

    monkeypatch.setattr(rotate, "prompt_password", no_prompt)
    for argv in (["--apply"], []):
        assert rotate.main(argv) == 2
        assert "error: no current keychain password" in capsys.readouterr().err
    assert not pass_file.exists()

    write_pass_file(aeh_home, OLD_SECRET)
    cases = [
        ((NEW_SECRET, OTHER_SECRET), "error: the new passwords do not match"),
        (("", ""), "error: the new password is empty"),
        ((OLD_SECRET, OLD_SECRET), "error: the new password equals the current one"),
    ]
    for answers, message in cases:
        monkeypatch.setattr(rotate, "prompt_password", prompts(*answers))
        assert rotate.main(["--apply"]) == 2
        assert message in capsys.readouterr().err
        assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"

    assert recorder.commands == []


def test_apply_without_profile_keychains_refuses_before_any_prompt(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--apply that finds no profile keychain refuses before any prompt and keeps the password file."""
    rotate = load_rotate()
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", no_prompt)
    recorder = SecurityRecorder(lambda _sub, _path: 0)
    monkeypatch.setattr(subprocess, "run", recorder)

    code = rotate.main(["--apply"])

    _out, err = capsys.readouterr()
    assert code == 2
    assert (
        "error: no profile keychains found; the password file was not changed"
        in err.splitlines()
    )
    assert recorder.commands == []
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"

    assert rotate.main([]) == 0
    assert (
        "would rotate 0 profile keychains (dry run; pass --apply to change them)"
        in capsys.readouterr().out.splitlines()
    )


def test_partial_run_says_to_rerun_with_the_same_new_password(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A partial run names the rerun with the same new password, not a count of keychains on the old one."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))

    def first_run(sub: str, path: str) -> int:
        return 0 if sub == SET_SUB and keychain_name(path) == "prof_a" else 1

    monkeypatch.setattr(subprocess, "run", SecurityRecorder(first_run))

    code = rotate.main(["--apply"])

    out, _err = capsys.readouterr()
    assert code == 1
    assert (
        f"kept {pass_file} (1 keychains not rotated; run again with the same new password)"
        in out.splitlines()
    )
    assert "still on the old password" not in out


def test_interrupted_run_prints_counts_and_keeps_the_file(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ctrl-C during the loop prints the counts so far, names the rerun and leaves the password file."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))

    def interrupt_on_prof_b(sub: str, path: str) -> int:
        if sub == SET_SUB and keychain_name(path) == "prof_b":
            raise KeyboardInterrupt
        return 0

    monkeypatch.setattr(subprocess, "run", SecurityRecorder(interrupt_on_prof_b))

    try:
        code = rotate.main(["--apply"])
    except KeyboardInterrupt:
        pytest.fail("keychain-rotate let the interrupt escape")

    out, err = capsys.readouterr()
    lines = out.splitlines()
    assert code == 1
    assert "rotated=1 already=0 failed=0" in lines
    assert (
        f"kept {pass_file} (interrupted; run again with the same new password)" in lines
    )
    assert not any(line.startswith("updated ") for line in lines)
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"
    for secret in (OLD_SECRET, NEW_SECRET):
        assert secret not in out
        assert secret not in err


def test_new_password_file_is_synced_before_the_rename(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new password reaches the disk before the rename that publishes it under the final name."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    monkeypatch.setattr(subprocess, "run", SecurityRecorder(lambda _sub, _path: 0))
    events: list[tuple[str, int]] = []
    real_fsync = os.fsync
    real_replace = os.replace

    def spy_fsync(fd: int) -> None:
        events.append(("fsync", os.fstat(fd).st_size))
        real_fsync(fd)

    def spy_replace(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
        if Path(dst).name == "keychain_pass":
            events.append(("replace", 0))
        real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "fsync", spy_fsync)
    monkeypatch.setattr(os, "replace", spy_replace)

    assert rotate.main(["--apply"]) == 0

    kinds = [kind for kind, _size in events]
    assert "replace" in kinds
    assert "fsync" in kinds[: kinds.index("replace")]
    synced_size = events[kinds.index("fsync")][1]
    assert synced_size == len((NEW_SECRET + "\n").encode("utf-8"))


def test_write_failure_after_rotation_names_the_recovery(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed write of the password file after a full rotation names the rerun and keeps the old file."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    monkeypatch.setattr(subprocess, "run", SecurityRecorder(lambda _sub, _path: 0))

    def fail_write(_new: str) -> Path:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(rotate, "_replace_pass_file", fail_write)

    code = rotate.main(["--apply"])

    out, err = capsys.readouterr()
    assert code == 1
    assert "error: cannot write" in err
    assert "run again with the same new password" in err
    assert not any(line.startswith("updated ") for line in out.splitlines())
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"
    for secret in (OLD_SECRET, NEW_SECRET):
        assert secret not in out
        assert secret not in err


def test_success_with_the_variable_set_prints_the_note(
    aeh_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A rotation that succeeds while AGY_KEYCHAIN_PASS is set prints the note about the stale variable."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b"])
    monkeypatch.setenv("AGY_KEYCHAIN_PASS", OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    monkeypatch.setattr(subprocess, "run", SecurityRecorder(lambda _sub, _path: 0))

    code = rotate.main(["--apply"])

    out, _err = capsys.readouterr()
    pass_file = aeh_home / PASS_FILE_REL
    assert code == 0
    assert (
        "note: AGY_KEYCHAIN_PASS is set and still holds the old value; update or unset it"
        in out.splitlines()
    )
    assert pass_file.read_text(encoding="utf-8") == NEW_SECRET + "\n"
    assert stat.S_IMODE(pass_file.stat().st_mode) == 0o600


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_interrupt_while_replacing_the_file_leaves_no_temporary_file(
    step: str, aeh_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C while the password file is written removes the temporary file and still propagates."""
    rotate = load_rotate()
    make_keychains(aeh_home, ["prof_a", "prof_b", "prof_c"])
    pass_file = write_pass_file(aeh_home, OLD_SECRET)
    monkeypatch.setattr(rotate, "prompt_password", prompts(NEW_SECRET, NEW_SECRET))
    monkeypatch.setattr(subprocess, "run", SecurityRecorder(lambda _sub, _path: 0))

    def interrupt(*_args: Any, **_kwargs: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(os, step, interrupt)

    with pytest.raises(KeyboardInterrupt):
        rotate.main(["--apply"])

    assert sorted(p.name for p in pass_file.parent.iterdir()) == ["keychain_pass"]
    assert pass_file.read_text(encoding="utf-8") == OLD_SECRET + "\n"

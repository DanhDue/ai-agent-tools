"""Integration tests for the `d3nexus check-exposure` command.

Covers BDD scenarios:
- AEH-HP-05
- AEH-EC-05
- AEH-ST-05
- AEH-AR-05
- AEH-FR-05
"""

from __future__ import annotations

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "check_exposure.py"
ALLOWLIST = REPO_ROOT / "scripts" / "exposure_allowlist.json"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
SECRET = "hunter" + "2"
UNLOCK_SUB = "unlock" + "-keychain"
CREATE_SUB = "create" + "-keychain"
SET_SUB = "set" + "-keychain-password"
PASS_FLAG = "-" + "p"
KC_NAME_UPPER = "KC_" + "PASS"
KC_NAME_LOWER = "kc_" + "pass"
ENV_NAME = "AGY_KEYCHAIN_" + "PASS"
FOREIGN_ADDRESS = "@".join(["someone", "gm" + "ail.com"])
VIETNAMESE_FINDINGS_LINE = (
    "1 findings in Vietnamese documents (run with --mirrors to list)"
)


@pytest.fixture(autouse=True)
def aeh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a temporary folder and keep git inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "AGY_KEYCHAIN_PASS"):
        monkeypatch.delenv(name, raising=False)
    return home


def _git(repo: Path, *args: str) -> None:
    """Run git in `repo` with a fixture identity on a reserved domain."""
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _make_repo(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    """A git repository under `tmp_path` that tracks `files`."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for name, content in files.items():
        data = content.encode("utf-8") if isinstance(content, str) else content
        (repo / name).write_bytes(data)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fixture")
    return repo


def _run_check(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run the script as a subprocess of this interpreter; REAL_HOME and HOME come from the fixture."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=240,
    )


def _tracked_text_file_count(root: Path) -> int:
    """Tracked files of `root` that HLD Module Contracts 8 reads: no NUL byte in the first 8000 bytes."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True
    ).stdout
    count = 0
    for name in out.split(b"\0"):
        if not name:
            continue
        try:
            with (root / os.fsdecode(name)).open("rb") as handle:
                if b"\0" not in handle.read(8000):
                    count += 1
        except OSError:
            continue
    return count


def _quoted(text: str) -> str:
    return '"' + text + '"'


def _flagged_samples() -> list[tuple[list[str], int]]:
    """Seven samples rule E2 flags: their lines and the index of the line the finding names."""
    q = _quoted
    return [
        (
            [
                f"security {UNLOCK_SUB} {PASS_FLAG} '{SECRET}' /tmp/aeh/login.keychain-db"
            ],
            0,
        ),
        (
            [
                f'security {SET_SUB} -o {SECRET} {PASS_FLAG} "$NEW_SECRET" /tmp/aeh/login.keychain-db'
            ],
            0,
        ),
        (
            [
                "cmd = [",
                f"    {q('security')},",
                f"    {q(CREATE_SUB)},",
                f"    {q(PASS_FLAG)},",
                f"    {q(SECRET)},",
                "    keychain_path,",
                "]",
            ],
            3,
        ),
        ([f"{KC_NAME_UPPER} = {q(SECRET)}"], 0),
        ([f"{KC_NAME_LOWER} = '{SECRET}'"], 0),
        ([f"{ENV_NAME} = {q(SECRET)}"], 0),
        ([f"value = os.environ.get({q(ENV_NAME)}, {q(SECRET)})"], 0),
    ]


def _clean_samples() -> list[list[str]]:
    """Eight samples rule E2 must not flag."""
    q = _quoted
    return [
        [
            f'security {UNLOCK_SUB} {PASS_FLAG} "$KEYCHAIN_SECRET" /tmp/aeh/login.keychain-db'
        ],
        [f"security {UNLOCK_SUB} {PASS_FLAG} <password> /tmp/aeh/login.keychain-db"],
        [
            f"cmd = [{q('security')}, {q(UNLOCK_SUB)}, {q(PASS_FLAG)}, password, keychain_path]"
        ],
        ['subprocess.run(["mkdir", "-p", "/tmp/aeh/dir"])'],
        [f"{KC_NAME_LOWER} = os.environ.get({q(ENV_NAME)})"],
        [f"value = os.getenv({q(ENV_NAME)}, fallback)"],
        ['keychain_pass_path = "/tmp/aeh/pass"'],
        [f"{KC_NAME_LOWER} = " + '""'],
    ]


def test_aeh_hp_05_allowlisted_tokens_pass(tmp_path: Path) -> None:
    """[AEH-HP-05] every address-shaped token on the allowlist passes and the count of files is printed."""
    repo = _make_repo(
        tmp_path,
        {
            "one.txt": "contact: user@example.com\n",
            "two.txt": "mirror a@b.example\nlogin admin:pw@db.internal\n",
            "three.txt": "decorator n@pytest.mark.skip\n",
        },
    )

    proc = _run_check("--root", str(repo), "--allowlist", str(ALLOWLIST), cwd=tmp_path)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[-1] == "check-exposure: ok (3 files)"


def test_aeh_ec_05_literal_password_in_four_spellings(tmp_path: Path) -> None:
    """[AEH-EC-05] rule E2 flags seven literal-password samples and none of the eight clean ones."""
    lines: list[str] = []
    expected: list[int] = []
    for sample, hit in _flagged_samples():
        expected.append(len(lines) + hit + 1)
        lines.extend(sample)
    for sample in _clean_samples():
        lines.extend(sample)
    repo = _make_repo(tmp_path, {"samples.txt": "\n".join(lines) + "\n"})

    proc = _run_check("--root", str(repo), "--allowlist", str(ALLOWLIST), cwd=tmp_path)

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == [
        *(f"samples.txt:{number} E2" for number in expected),
        "check-exposure: 7 findings",
    ]
    assert SECRET not in proc.stdout + proc.stderr


def test_aeh_st_05_profile_name_warns_address_fails_and_fix_clears(
    tmp_path: Path, aeh_home: Path
) -> None:
    """[AEH-ST-05] a profile name is a warning, an account address is a failure, and the fix clears it."""
    profiles = aeh_home / "antigravity_homes"
    (profiles / "alphaprofile").mkdir(parents=True)
    (profiles / "beta").mkdir()
    repo = _make_repo(
        tmp_path,
        {
            "one.txt": "owner alphaprofile\n",
            "two.txt": "dir alphaprofile here\n",
            "three.txt": "beta only\nsecond line\nthird line\n",
        },
    )
    args = ("--root", str(repo), "--allowlist", str(ALLOWLIST))

    first = _run_check(*args, cwd=tmp_path)
    (repo / "three.txt").write_text(
        f"beta only\nsecond line\ncontact {FOREIGN_ADDRESS}\n", encoding="utf-8"
    )
    second = _run_check(*args, cwd=tmp_path)
    (repo / "three.txt").write_text(
        "beta only\nsecond line\ncontact user@example.com\n", encoding="utf-8"
    )
    third = _run_check(*args, cwd=tmp_path)

    assert first.returncode == 0, first.stdout + first.stderr
    assert (
        "WARN E3 2 tracked files name a host profile directory"
        in first.stdout.splitlines()
    )
    assert second.returncode == 1, second.stdout + second.stderr
    assert "three.txt:3 E1" in second.stdout.splitlines()
    assert third.returncode == 0, third.stdout + third.stderr
    for proc in (first, second, third):
        assert "alphaprofile" not in proc.stdout + proc.stderr
        assert FOREIGN_ADDRESS not in proc.stdout + proc.stderr


def test_aeh_ar_05_kit_passes_own_check_command_and_allowlist_agreed() -> None:
    """[AEH-AR-05] the kit passes its own check, the command is registered and the allowlist holds the agreed entries."""
    proc = _run_check(cwd=REPO_ROOT)
    expected = _tracked_text_file_count(REPO_ROOT)

    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert expected > 0
    assert proc.stdout.splitlines()[-1] == f"check-exposure: ok ({expected} files)"

    loader = SourceFileLoader("d3nexus_bin_aeh", str(D3NEXUS_BIN))
    spec = spec_from_loader(loader.name, loader)
    assert spec is not None
    module = module_from_spec(spec)
    loader.exec_module(module)
    assert module.SUBCOMMANDS["check-exposure"] == "scripts/check_exposure.py"

    assert json.loads(ALLOWLIST.read_text(encoding="utf-8")) == {
        "version": 1,
        "domains": ["example.com", "example.net", "example.org"],
        "suffixes": [
            ".example",
            ".internal",
            ".invalid",
            ".local",
            ".localhost",
            ".test",
        ],
        "exact": [
            "abc123@o1.ingest.sentry.io",
            "n@pytest.mark.skip",
            "n@router.post",
        ],
    }


def test_aeh_fr_05_stops_on_bad_input_skips_binary_and_counts_vietnamese(
    tmp_path: Path,
) -> None:
    """[AEH-FR-05] a bad allowlist or root stops the check, a binary file is skipped, a Vietnamese document is a count."""
    repo = _make_repo(
        tmp_path,
        {
            "payload.bin": b"\x00\x01 " + FOREIGN_ADDRESS.encode("ascii") + b"\n",
            "notes.vi.md": f"contact {FOREIGN_ADDRESS}\nsecond line\n",
            "plain.txt": "nothing here\n",
        },
    )
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    not_a_repo = tmp_path / "plain_folder"
    not_a_repo.mkdir()

    missing_list = _run_check(
        "--root", str(repo), "--allowlist", str(tmp_path / "missing.json"), cwd=tmp_path
    )
    broken_list = _run_check(
        "--root", str(repo), "--allowlist", str(broken), cwd=tmp_path
    )
    no_repo = _run_check(
        "--root", str(not_a_repo), "--allowlist", str(ALLOWLIST), cwd=tmp_path
    )
    counted = _run_check(
        "--root", str(repo), "--allowlist", str(ALLOWLIST), cwd=tmp_path
    )
    listed = _run_check(
        "--root", str(repo), "--allowlist", str(ALLOWLIST), "--mirrors", cwd=tmp_path
    )

    assert missing_list.returncode == 2
    assert missing_list.stderr.startswith("error: allowlist")
    assert broken_list.returncode == 2
    assert broken_list.stderr.startswith("error: allowlist")
    assert no_repo.returncode == 2
    assert no_repo.stderr.startswith("error: not a git repository")
    assert counted.returncode == 1, counted.stdout + counted.stderr
    counted_lines = counted.stdout.splitlines()
    assert VIETNAMESE_FINDINGS_LINE in counted_lines
    assert not [
        line for line in counted_lines if "notes.vi.md" in line or "payload.bin" in line
    ]
    assert listed.returncode == 1, listed.stdout + listed.stderr
    assert "notes.vi.md:1 E1" in listed.stdout.splitlines()
    assert not [line for line in listed.stdout.splitlines() if "payload.bin" in line]
    for proc in (missing_list, broken_list, no_repo, counted, listed):
        assert FOREIGN_ADDRESS not in proc.stdout + proc.stderr


def test_allowlist_refuses_a_non_integer_version_and_a_bare_suffix(
    tmp_path: Path,
) -> None:
    """An allowlist whose version is not the integer 1, or whose suffix is not a dotted domain, stops the check."""
    repo = _make_repo(tmp_path, {"clean.txt": "nothing here\n"})
    kit = json.loads(ALLOWLIST.read_text(encoding="utf-8"))
    changes: list[dict[str, object]] = [
        {"version": True},
        {"version": 1.0},
        {"suffixes": [""]},
        {"suffixes": ["mail.com"]},
        {"suffixes": ["."]},
    ]

    for index, change in enumerate(changes):
        broken = tmp_path / f"allowlist_{index}.json"
        broken.write_text(json.dumps({**kit, **change}), encoding="utf-8")

        proc = _run_check("--root", str(repo), "--allowlist", str(broken), cwd=tmp_path)

        assert proc.returncode == 2, (change, proc.stdout + proc.stderr)
        assert proc.stderr.startswith("error: allowlist"), (change, proc.stderr)

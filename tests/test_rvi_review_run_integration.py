"""Task 09 of reviewer_isolation: reviews run without secrets and in the sandbox.

Covers BDD Scenarios:
- RVI-HP-09: the checks see the secret files and the reviewer does not
- RVI-EC-12: the record names the places that the strip did not search
- RVI-ST-11: the record tells how each reviewer was limited
- RVI-AR-10: the review runner puts every run of Kiro and Claude into the sandbox
- RVI-FR-12: no reviewer starts while a secret file is still in the copy
- RVI-FR-13: the next provider is asked when the sandbox is not available

Every review is one run of `run_external_review.py` on the command line, in a temporary repository, with
stand-in reviewers as the only agent CLIs on the `PATH`. A sandboxed stand-in writes its evidence into the cache
folder of its CLI under the temporary home, the one place outside its copy where the rules let it write. A test
that says "the reviewer was not started" by a missing file relies on that folder, so the file could exist.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import rvi_support

PROVIDERS = ("kiro", "claude", "codex", "agy")
PASS = 'echo "Verdict: PASS"'
KEY = "KEY-MATERIAL-7f3a"


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`, and no git pointer of the host reaches it."""
    env = rvi_support.environment(
        tmp_path,
        D3NEXUS_LOCK_DIR=str(tmp_path / "locks"),
        D3NEXUS_WORKER_DIR=str(tmp_path / "workers"),
    )
    for name in ("HOME", "REAL_HOME", "D3NEXUS_LOCK_DIR", "D3NEXUS_WORKER_DIR"):
        monkeypatch.setenv(name, env[name])
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


def _write(path: Path, text: str) -> Path:
    """Write `text` to `path`, with its folders, and return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _with_secrets(repo: Path, *, properties: bool = True, cache: bool = False) -> None:
    """Put the ignored file `secureFiles/key.jks`, and when asked `local.properties` and the cache `target`, into `repo`."""
    _write(repo / "secureFiles" / "key.jks", KEY)
    if properties:
        _write(repo / "local.properties", "sdk.dir=/nowhere\n")
    if cache:
        _write(repo / "target" / "old.txt", "original")


def _evidence(folder: Path, provider: str, name: str) -> Path:
    """The file `name` that the stand-in of `provider` writes where its CLI is allowed to write."""
    return rvi_support.state_folder(folder / "home", provider) / name


def _round(repo: Path, kind: str = "code") -> str:
    """The last round of the record of `repo`; the review must have recorded one."""
    return rvi_support.record(repo, kind)


@rvi_support.needs_sandbox
def test_rvi_hp_09_the_checks_see_the_secret_files_and_the_reviewer_does_not(
    tmp_path: Path,
) -> None:
    """[RVI-HP-09] [Tier C - Integration] the checks see the secret files and the reviewer does not."""
    listing = (
        '/usr/bin/find . -path ./.git -prune -o -print > "@STATE@/listing.txt"\n' + PASS
    )
    for provider in PROVIDERS:
        folder = tmp_path / provider
        found = folder / "found.txt"
        repo = rvi_support.review_repository(
            folder, f"/bin/ls secureFiles/key.jks local.properties > {found}"
        )
        _with_secrets(repo)
        bin_dir = rvi_support.stub_bin(folder, {provider: listing})

        done = rvi_support.review(repo, folder, bin_dir, "--cli", provider)

        assert done.returncode == 0, f"{provider}: {done.stderr}"
        assert found.read_text(encoding="utf-8").split() == [
            "local.properties",
            "secureFiles/key.jks",
        ], provider
        seen = _evidence(folder, provider, "listing.txt").read_text(encoding="utf-8")
        assert "src/app.py" in seen, f"{provider}: the reviewer listed no source file"
        for name in ("secureFiles", "key.jks", "local.properties"):
            assert name not in seen, f"{provider} saw {name}"
        text = _round(repo)
        for line in (
            "- **Status**: completed",
            "- **Verdict**: PASS",
            f"- **CLI**: {provider}",
        ):
            assert line in text, f"{provider}: {line}"
        assert (repo / "secureFiles" / "key.jks").read_text(encoding="utf-8") == KEY
        assert (repo / "local.properties").is_file()


def test_rvi_ec_12_the_record_names_the_places_that_the_strip_did_not_search(
    tmp_path: Path,
) -> None:
    """[RVI-EC-12] [Tier C - Integration] the record names the places that the strip did not search."""
    repo = rvi_support.review_repository(
        tmp_path, "/bin/cp secureFiles/key.jks target/copied.jks.txt"
    )
    _with_secrets(repo, properties=False, cache=True)
    bin_dir = rvi_support.stub_bin(tmp_path, {"codex": PASS})

    done = rvi_support.review(repo, tmp_path, bin_dir, "--cli", "codex")

    assert done.returncode == 0, done.stderr
    assert (
        "- **Secrets**: 1 removed by name; not searched: target, files and output of the checks\n"
        in _round(repo)
    )
    record = (repo / ".devtool" / "epic" / "demo" / "review_results.md").read_text(
        encoding="utf-8"
    )
    assert "key.jks" not in record
    assert KEY not in record


@rvi_support.needs_sandbox
def test_rvi_st_11_the_record_tells_how_each_reviewer_was_limited(
    tmp_path: Path,
) -> None:
    """[RVI-ST-11] [Tier C - Integration] the record tells how each reviewer was limited."""
    limited = {
        "kiro": "sandbox-exec",
        "claude": "sandbox-exec; open: login keychain, ANTHROPIC_API_KEY",
        "codex": "provider limits",
        "agy": "provider limits",
    }
    for provider, sandbox in limited.items():
        folder = tmp_path / provider
        repo = rvi_support.principal_repository(folder)
        bin_dir = rvi_support.stub_bin(folder, {provider: PASS})
        login = {"ANTHROPIC_API_KEY": "rvi-not-a-key"} if provider == "claude" else {}

        done = rvi_support.review(
            repo, folder, bin_dir, "--cli", provider, kind="principal", variables=login
        )

        assert done.returncode == 0, f"{provider}: {done.stderr}"
        text = _round(repo, "principal")
        assert f"- **Sandbox**: {sandbox}\n" in text, provider
        assert "- **Secrets**: none copied\n" in text, provider

    # The check reads a record of an older kit, without the two lines, as it reads the same record with them.
    folder = tmp_path / "old"
    repo = rvi_support.principal_repository(folder)
    finding = (
        'echo "Verdict: CHANGES REQUIRED"\n'
        'echo "[Important] task_2:Decisions Already Made — persist_track returns a dict. Proposed: keep it."'
    )
    bin_dir = rvi_support.stub_bin(folder, {"codex": finding})
    done = rvi_support.review(repo, folder, bin_dir, "--cli", "codex", kind="principal")
    assert done.returncode == 1, done.stderr
    record = repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
    new = record.read_text(encoding="utf-8")
    assert "- **Sandbox**: provider limits\n" in new

    def check() -> tuple[int, str]:
        proc = subprocess.run(
            [
                sys.executable,
                str(rvi_support.REVIEW_SCRIPT),
                "check",
                "--kind",
                "principal",
            ]
            + ["--epic-dir", "demo_epic"],
            cwd=repo,
            env=rvi_support.environment(folder, PATH=str(bin_dir)),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc.returncode, proc.stdout

    with_lines = check()
    record.write_text(
        "".join(
            line
            for line in new.splitlines(keepends=True)
            if not line.startswith(("- **Sandbox**:", "- **Secrets**:"))
        ),
        encoding="utf-8",
    )
    assert "- **Sandbox**" not in record.read_text(encoding="utf-8")
    assert check() == with_lines
    assert with_lines[0] == 1
    assert "undecided: #1 Important" in with_lines[1]


@rvi_support.needs_sandbox
def test_rvi_ar_10_the_review_runner_puts_every_run_of_kiro_and_claude_into_the_sandbox(
    tmp_path: Path,
) -> None:
    """[RVI-AR-10] [Tier C - Integration] the review runner puts every run of Kiro and Claude into the sandbox."""
    written: set[str] = set()
    for kind in ("principal", "code"):
        for provider in PROVIDERS:
            folder = tmp_path / f"{provider}-{kind}"
            repo = (
                rvi_support.principal_repository(folder)
                if kind == "principal"
                else rvi_support.review_repository(folder)
            )
            out = repo / "rvi-out"
            out.mkdir()
            name = f"{provider}-{kind}.txt"
            body = (
                f'( echo x > "{out}/{name}" ) 2>/dev/null\n'
                'echo ran > "@STATE@/ran.txt"\n' + PASS
            )
            bin_dir = rvi_support.stub_bin(folder, {provider: body})

            done = rvi_support.review(
                repo, folder, bin_dir, "--cli", provider, kind=kind
            )

            assert done.returncode == 0, f"{provider} {kind}: {done.stderr}"
            assert _evidence(folder, provider, "ran.txt").is_file(), (provider, kind)
            assert "- **Status**: completed" in _round(repo, kind), (provider, kind)
            written.update(item.name for item in out.iterdir())

    assert written == {
        f"{provider}-{kind}.txt"
        for provider in ("codex", "agy")
        for kind in ("principal", "code")
    }


@rvi_support.needs_sandbox
def test_rvi_fr_12_no_reviewer_starts_while_a_secret_file_is_still_in_the_copy(
    tmp_path: Path,
) -> None:
    """[RVI-FR-12] [Tier C - Integration] no reviewer starts while a secret file is still in the copy."""
    for provider in PROVIDERS:
        folder = tmp_path / provider
        repo = rvi_support.review_repository(folder, "/bin/chmod a-w secureFiles")
        _with_secrets(repo)
        started = '/usr/bin/touch "@STATE@/started.txt"\n' + PASS
        bin_dir = rvi_support.stub_bin(folder, {provider: started})

        done = rvi_support.review(repo, folder, bin_dir, "--cli", provider)

        assert done.returncode == 2, f"{provider}: {done.stderr}"
        for text in (done.stderr, done.stdout):
            assert "key.jks" not in text
        assert "Secret files" in done.stderr
        assert "a listed file could not be removed from the review copy" in done.stderr
        assert not _evidence(folder, provider, "started.txt").exists(), provider
        assert not (repo / ".devtool" / "epic" / "demo" / "review_results.md").exists()
        assert list((repo / ".worktrees").glob("*-review-*")) == [], provider


def test_rvi_fr_13_the_next_provider_is_asked_when_the_sandbox_is_not_available(
    tmp_path: Path,
) -> None:
    """[RVI-FR-13] [Tier C - Integration] the next provider is asked when the sandbox is not available."""
    started = '/usr/bin/touch "@STATE@/started.txt"\n' + PASS
    for order, recorded in (
        (["kiro", "claude", "codex"], "codex"),
        (["kiro", "claude"], None),
    ):
        folder = tmp_path / "-".join(order)
        repo = rvi_support.review_repository(folder)
        _write(
            repo / ".devtool" / "review_config.json",
            json.dumps({"provider_priority": order}),
        )
        rvi_support.git(repo, "add", "-A")
        rvi_support.git(repo, "commit", "-q", "-m", "order")
        bin_dir = rvi_support.stub_bin(folder, {name: started for name in order})

        done = rvi_support.review(
            repo, folder, bin_dir, "--auto-quota", without_sandbox=True
        )

        for name in ("kiro", "claude"):
            assert not _evidence(folder, name, "started.txt").exists(), (order, name)
        if recorded is None:
            assert done.returncode == 3, done.stderr
            for name in ("kiro", "claude"):
                assert f"{name}/default: SKIPPED (sandbox unavailable" in done.stderr
            continue
        assert done.returncode == 0, done.stderr
        text = _round(repo)
        assert f"- **CLI**: {recorded}" in text
        assert _evidence(folder, recorded, "started.txt").is_file()
        for name in ("kiro", "claude"):
            assert f"{name}/default: SKIPPED (sandbox unavailable" in text


@rvi_support.needs_sandbox
def test_the_next_reviewer_gets_a_fresh_copy(tmp_path: Path) -> None:
    """A sandboxed reviewer that gave no verdict leaves nothing behind for the next one; a used copy that stays stops the review."""
    leave_files = (
        'echo ran > "@STATE@/ran.txt"\n'
        'echo "VALUE = 2" > src/app.py\n'
        "/bin/mkdir -p rvi-out\n"
        "echo x > rvi-out/new.txt\n"
        "echo changed > target/old.txt\n"
        "echo x > target/new.txt\n"
        '{ cat target/old.txt; cat target/new.txt; } > "@STATE@/written.txt"\n'
    )
    protect = (
        'echo ran > "@STATE@/ran.txt"\n'
        'echo "VALUE = 2" > src/app.py\n'
        "/usr/bin/chflags uchg target/old.txt\n"
    )
    look = (
        '/usr/bin/touch "@STATE@/started.txt"\n'
        '{ echo "app=$(cat src/app.py)"; echo "old=$(cat target/old.txt)"\n'
        '  test -e target/new.txt && echo "new=present"; test -e rvi-out/new.txt && echo "ignored=present"\n'
        '  /usr/bin/find . -name "key.jks" -o -name secureFiles; } > "@STATE@/seen.txt"\n'
    ) + PASS

    def run(
        case: str, kiro: str
    ) -> tuple[Path, Path, subprocess.CompletedProcess[str]]:
        folder = tmp_path / case
        repo = rvi_support.review_repository(folder)
        _with_secrets(repo, properties=False, cache=True)
        _write(
            repo / ".devtool" / "review_config.json",
            json.dumps({"provider_priority": ["kiro", "codex"]}),
        )
        rvi_support.git(repo, "add", "-A")
        rvi_support.git(repo, "commit", "-q", "-m", "order")
        bin_dir = _with_usage_tools(
            rvi_support.stub_bin(folder, {"kiro": kiro, "codex": look})
        )
        return folder, repo, rvi_support.review(repo, folder, bin_dir, "--auto-quota")

    folder, repo, done = run("first", leave_files + PASS)
    assert done.returncode == 0, done.stderr
    assert _evidence(folder, "kiro", "ran.txt").is_file()
    # The writes of the first reviewer to `target/` succeeded, so the fresh copy is what removed them.
    assert (
        _evidence(folder, "kiro", "written.txt").read_text(encoding="utf-8")
        == "changed\nx\n"
    )
    assert (
        _evidence(folder, "codex", "seen.txt").read_text(encoding="utf-8")
        == "app=VALUE = 1\nold=original\n"
    )
    text = _round(repo)
    assert "- **CLI**: codex" in text
    assert (
        "- **Secrets**: 1 removed by name; not searched: target, files and output of the checks\n"
        in text
    )

    try:
        folder, repo, done = run("second", protect + PASS)
        assert done.returncode == 2, done.stderr
        assert "the used review copy could not be removed" in done.stderr
        assert _evidence(folder, "kiro", "ran.txt").is_file()
        assert not _evidence(folder, "codex", "started.txt").exists()
    finally:
        for copy in (tmp_path / "second" / "repo" / ".worktrees").glob("*-review-*"):
            with contextlib.suppress(OSError):
                subprocess.run(
                    ["/usr/bin/chflags", "-R", "nouchg", str(copy)],
                    check=False,
                    timeout=60,
                )


# Drivers that load the changed runner and change one place of it; `rvi_support.review` starts the one that a test names.
_NOT_STARTED_DRIVER = """
import contextlib
import sys

sys.path[:0] = sys.argv[1:3]
import reviewer_sandbox


@contextlib.contextmanager
def refuses(argv, env, *, copy=None):
    (copy / "rvi-out").mkdir(exist_ok=True)
    (copy / "rvi-out" / "kept.txt").write_text("kept\\n", encoding="utf-8")
    raise reviewer_sandbox.SandboxUnavailable("sandbox lost while starting")
    yield


reviewer_sandbox.unavailable_reason = lambda: None
reviewer_sandbox.sandboxed = refuses
import run_external_review

sys.exit(run_external_review.main(sys.argv[3:]))
"""
_MORE_MOUNTS_DRIVER = """
import sys

sys.path[:0] = sys.argv[1:3]
import run_external_review
import manage_worker_pool

real_link = manage_worker_pool.link_shared_caches
calls = []


def link(source, copy):
    mounts = list(real_link(source, copy))
    calls.append(copy)
    if len(calls) > 1:
        (copy / "extra-cache").mkdir(exist_ok=True)
        mounts.append("extra-cache")
    return mounts


manage_worker_pool.link_shared_caches = link
sys.exit(run_external_review.main(sys.argv[3:]))
"""
_NO_QUOTA_MODULE_DRIVER = """
import os
import sys
from pathlib import Path

sys.path[:0] = sys.argv[1:3]
import reviewer_sandbox

reviewer_sandbox.unavailable_reason = lambda: None
import run_external_review

run_external_review._AGY_QUOTA_PATH = Path(os.environ["RVI_AGY_QUOTA_PATH"])
sys.exit(run_external_review.main(sys.argv[3:]))
"""


def _priority(repo: Path, *order: str) -> None:
    """Commit the provider order `order` as the review configuration of `repo`."""
    _write(
        repo / ".devtool" / "review_config.json",
        json.dumps({"provider_priority": list(order)}),
    )
    rvi_support.git(repo, "add", "-A")
    rvi_support.git(repo, "commit", "-q", "-m", "order")


def _with_usage_tools(bin_dir: Path) -> Path:
    """Put `lsof` and `ps` on the `PATH` of the run: the renewal of a used copy asks who uses it."""
    for tool in ("lsof", "ps"):
        found = shutil.which(tool)
        assert found is not None, f"{tool} is not on the PATH of the host"
        if not (bin_dir / tool).exists():
            (bin_dir / tool).symlink_to(found)
    return bin_dir


@rvi_support.needs_sandbox
def test_a_renewal_that_git_refuses_stops_the_review_before_the_next_reviewer(
    tmp_path: Path,
) -> None:
    """A failing `git worktree add` in the renewal ends the run with exit code 2 and no round, before the next heartbeat; this test carries no scenario id."""
    repo = rvi_support.review_repository(tmp_path)
    _with_secrets(repo, properties=False, cache=True)
    _priority(repo, "kiro", "codex")
    leave = (
        'echo ran > "@STATE@/ran.txt"\n'
        'echo "VALUE = 2" > src/app.py\n'
        "echo x > target/new.txt\n" + PASS
    )
    started = '/usr/bin/touch "@STATE@/started.txt"\n' + PASS
    bin_dir = _with_usage_tools(
        rvi_support.stub_bin(tmp_path, {"kiro": leave, "codex": started})
    )
    # The first `git worktree add` of a review copy works, the second one (the renewal) is refused.
    real_git = bin_dir / "git"
    target = real_git.resolve()
    real_git.unlink()
    rvi_support.stub(
        bin_dir,
        "git",
        'case "$*" in\n'
        '  *"worktree add"*-review-*)\n'
        f'    if [ -e "{tmp_path}/first-add" ]; then echo "fatal: refused" >&2; exit 128; fi\n'
        f'    : > "{tmp_path}/first-add";;\n'
        "esac\n"
        f'exec "{target}" "$@"',
    )

    done = rvi_support.review(repo, tmp_path, bin_dir, "--auto-quota")

    assert done.returncode == 2, done.stderr
    assert "Traceback" not in done.stderr
    assert (
        "detached review worktree blocked: no fresh copy for the next reviewer: RuntimeError"
        in done.stderr
    )
    assert _evidence(tmp_path, "kiro", "ran.txt").is_file()
    assert not _evidence(tmp_path, "codex", "started.txt").exists()
    assert not (repo / ".devtool" / "epic" / "demo" / "review_results.md").exists()
    heartbeat = json.loads(
        (repo / ".devtool" / "state" / "demo.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    assert heartbeat["review_state"]["cli"] == "kiro"


def test_a_reviewer_that_never_started_does_not_use_up_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy is renewed only after a reviewer program was started; this test carries no scenario id."""
    repo = rvi_support.review_repository(tmp_path)
    _priority(repo, "kiro", "codex")
    look = (
        '{ test -e rvi-out/kept.txt && echo "kept=present"; } > "@STATE@/seen.txt"\n'
        + PASS
    )
    bin_dir = _with_usage_tools(
        rvi_support.stub_bin(tmp_path, {"kiro": PASS, "codex": look})
    )
    monkeypatch.setattr(rvi_support, "_DRIVER", _NOT_STARTED_DRIVER)

    done = rvi_support.review(
        repo, tmp_path, bin_dir, "--auto-quota", without_sandbox=True
    )

    assert done.returncode == 0, done.stderr
    assert "- **CLI**: codex" in _round(repo)
    seen = _evidence(tmp_path, "codex", "seen.txt").read_text(encoding="utf-8")
    assert seen == "kept=present\n"


@rvi_support.needs_sandbox
def test_the_renewed_copy_brings_its_own_cache_folders_into_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The `Secrets` line names the cache folders of the copy that the verdict came from; this test carries no scenario id."""
    repo = rvi_support.review_repository(tmp_path)
    _with_secrets(repo, properties=False, cache=True)
    _priority(repo, "kiro", "codex")
    leave = (
        'echo ran > "@STATE@/ran.txt"\n'
        'echo "VALUE = 2" > src/app.py\n'
        "echo x > target/new.txt\n" + PASS
    )
    bin_dir = _with_usage_tools(
        rvi_support.stub_bin(tmp_path, {"kiro": leave, "codex": PASS})
    )
    monkeypatch.setattr(rvi_support, "_DRIVER", _MORE_MOUNTS_DRIVER)

    done = rvi_support.review(
        repo, tmp_path, bin_dir, "--auto-quota", without_sandbox=True
    )

    assert done.returncode == 0, done.stderr
    assert _evidence(tmp_path, "kiro", "ran.txt").is_file()
    assert (
        "- **Secrets**: 1 removed by name; not searched: extra-cache, target, files and output of the checks\n"
        in _round(repo)
    )


def test_a_cache_folder_with_a_secret_name_in_its_path_is_not_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The `Secrets` line leaves a folder out when any part of its path is a secret name; this test carries no scenario id."""
    monkeypatch.syspath_prepend(str(rvi_support.KIT / "scripts"))
    monkeypatch.syspath_prepend(str(rvi_support.DEV_SCRIPTS))
    runner = importlib.import_module("run_external_review")

    note = runner._secrets_note(
        2, ["secureFiles/build", "app/local.properties/out", "app/build", "target"]
    )

    assert note == (
        "2 removed by name; not searched: app/build, target, files and output of the checks"
    )


def test_a_missing_quota_module_skips_the_candidate_and_names_the_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider whose login check cannot load `agy_quota.py` is skipped like any failed check; this test carries no scenario id."""
    repo = rvi_support.review_repository(tmp_path)
    bin_dir = rvi_support.stub_bin(tmp_path, {"claude": PASS})
    monkeypatch.setattr(rvi_support, "_DRIVER", _NO_QUOTA_MODULE_DRIVER)

    done = rvi_support.review(
        repo,
        tmp_path,
        bin_dir,
        "--cli",
        "claude",
        without_sandbox=True,
        variables={"RVI_AGY_QUOTA_PATH": str(tmp_path / "missing" / "agy_quota.py")},
    )

    assert "Traceback" not in done.stderr, done.stderr
    assert done.returncode == 3, done.stderr
    assert (
        "claude/default: SKIPPED (login check failed: FileNotFoundError)" in done.stderr
    )
    assert not _evidence(tmp_path, "claude", "started.txt").exists()

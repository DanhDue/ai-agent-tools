"""Task 05 of reviewer_isolation: Stage 4 touches one epic.

Covers BDD Scenarios:
- RVI-HP-05: a landing keeps the ledger rows of other epics out of its commit
- RVI-HP-06: a merge of the base into the branch follows the commit format
- RVI-EC-07: archive-done archives the epic it is called for
- RVI-ST-06: a row that another program adds during a landing is kept
- RVI-ST-07: a killed landing loses no ledger row
- RVI-ST-08: a slot that is still used survives the landing and goes away later
- RVI-AR-04: a rejected merge leaves the ledgers byte for byte
- RVI-FR-06: a failed check after the merge puts everything back
- RVI-FR-07: land changes nothing when a condition for the ledger rows is broken
- RVI-FR-08: rows that cannot be put back are reported and kept
"""

from __future__ import annotations

from collections.abc import Callable
import dataclasses
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from typing import Any

import pytest

import rvi_support

KIT_SKILLS = rvi_support.KIT / "skills"
FINISH_SCRIPTS = KIT_SKILLS / "finishing-a-development-branch" / "resources" / "scripts"
INTEGRATE = FINISH_SCRIPTS / "integrate_branch.py"
SYNC = (
    KIT_SKILLS / "dev-implementation" / "resources" / "scripts" / "sync_task_status.py"
)
POOL = (
    KIT_SKILLS
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "manage_worker_pool.py"
)
SLEEP = shutil.which("sleep") or "/bin/sleep"

GATE = ".devtool/GATE_LEDGER.md"
PROJECT = ".devtool/PROJECT_LEDGER.md"
SEED = {
    GATE: "# Gate ledger\n| gate | epic |\n| 1 | seed |\n",
    PROJECT: "# Project ledger\n- seed milestone\n",
}
TITLE = "[DEMO] Merge epic/demo"
SLOT_BRANCH = "epic/demo-slot-1"

BRANCH_GATE = "- branch gate row"
BRANCH_PROJECT = "- branch project row"
FOREIGN_A = "- foreign row a"
FOREIGN_B = "- foreign row b"
FOREIGN_C = "- foreign row c"
HOOK_ROW = "- row of the hook"

# A Python process that runs `integrate_branch.main` after it has changed one function, as `argv[2]` says.
CHILD = """
import os
import signal
import sys

sys.path.insert(0, sys.argv[1])
import _ledger_set_aside
import integrate_branch


def kill(*_args, **_kwargs):
    os.kill(os.getpid(), signal.SIGKILL)


def kill_behind(module, name):
    original = getattr(module, name)

    def wrapper(*args, **kwargs):
        original(*args, **kwargs)
        kill()

    setattr(module, name, wrapper)


spot = sys.argv[2]
if spot == "set-aside":
    kill_behind(_ledger_set_aside, "set_aside")
elif spot == "merge":
    integrate_branch.check_landed = kill
elif spot == "put-back":
    _ledger_set_aside._discard = kill
elif spot == "short-lock":
    _ledger_set_aside.LOCK_WAIT_SEC = 0.3
sys.exit(integrate_branch.main(sys.argv[3:]))
"""
# A Python process that holds the write lock of the checkout in `argv[2]` until its input ends.
LOCK_HOLDER = """
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import _worker_records

with _worker_records.checkout_guard(Path(sys.argv[2]), real_home=None):
    print("held", flush=True)
    sys.stdin.read()
"""


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])


def _environment(case: Path, **overrides: str) -> dict[str, str]:
    """The `rvi_support` environment with a lock folder and a worker folder of the case."""
    values = {
        "D3NEXUS_LOCK_DIR": str(case / "locks"),
        "D3NEXUS_WORKER_DIR": str(case / "workers"),
        "WORKSPACE_ROOT": str(case / "repo"),
        **overrides,
    }
    return rvi_support.environment(case, **values)


def _append(path: Path, *rows: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write("".join(f"{row}\n" for row in rows))


def _edit(path: Path, change: Callable[[bytes], bytes]) -> None:
    path.write_bytes(change(path.read_bytes()))


def _has_branch(repo: Path, branch: str) -> bool:
    done = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--verify",
            "--quiet",
            f"refs/heads/{branch}",
        ],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


@dataclasses.dataclass
class Landing:
    """A repository with a main checkout, the worktree of the verified branch `epic/demo` and its environment."""

    repo: Path
    epic: Path
    sha: str
    env: dict[str, str]

    def run(
        self, *args: str, child: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run `integrate_branch.py <args>` in the worktree of the branch; `child` names a function to change first."""
        command = [sys.executable, str(INTEGRATE), *args]
        if child is not None:
            command = [sys.executable, "-c", CHILD, str(FINISH_SCRIPTS), child, *args]
        return subprocess.run(
            command,
            cwd=self.epic,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )

    def land(self, child: str | None = None) -> subprocess.CompletedProcess[str]:
        return self.run(
            "land",
            "--base",
            "main",
            "--verified",
            self.sha,
            "--title",
            TITLE,
            "--no-fetch",
            "--format",
            "json",
            child=child,
        )

    def restore(self) -> subprocess.CompletedProcess[str]:
        return self.run("restore-ledgers", "--base", "main", "--format", "json")

    def main_head(self) -> str:
        return rvi_support.git(self.repo, "rev-parse", "main")

    def digest(self, rel: str) -> str:
        return hashlib.sha256((self.repo / rel).read_bytes()).hexdigest()

    def rows(self, rel: str) -> list[str]:
        return (self.repo / rel).read_text(encoding="utf-8").splitlines()

    def committed(self, rel: str) -> list[str]:
        return rvi_support.git(self.repo, "show", f"main:{rel}").splitlines()

    def uncommitted_additions(self) -> list[str]:
        """The rows that the main checkout holds beyond its HEAD, in the order of `git diff`."""
        diff = rvi_support.git(self.repo, "diff", "HEAD", "--unified=0", "--no-color")
        return [
            line[1:]
            for line in diff.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        ]

    def hook(self, name: str, body: str) -> None:
        folder = rvi_support.git(
            self.repo, "rev-parse", "--path-format=absolute", "--git-path", "hooks"
        )
        rvi_support.stub(Path(folder), name, body)

    def aside_root(self) -> Path:
        common = rvi_support.git(
            self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        return Path(common).resolve() / "d3nexus" / "ledger-set-aside"

    def aside_folders(self) -> list[Path]:
        root = self.aside_root()
        return sorted(root.iterdir()) if root.is_dir() else []

    def snapshot(self) -> dict[str, Any]:
        """Every file of the main checkout that git knows or shows, its HEAD and its status."""
        names = rvi_support.git(
            self.repo, "ls-files", "-co", "--exclude-standard"
        ).splitlines()
        files: dict[str, Any] = {}
        for name in names:
            path = self.repo / name
            if path.is_symlink():
                files[name] = ("link", os.readlink(path))
            else:
                files[name] = path.read_bytes() if path.is_file() else None
        return {
            "files": files,
            "head": self.main_head(),
            "status": rvi_support.git(self.repo, "status", "--porcelain", "-uall"),
            "staged": rvi_support.git(self.repo, "diff", "--cached"),
        }


def _landing(
    tmp_path: Path,
    name: str,
    *,
    branch_rows: dict[str, list[str]] | None = None,
    foreign_rows: dict[str, list[str]] | None = None,
) -> Landing:
    """A verified branch that adds rows to both ledgers, and a main checkout that holds `foreign_rows` uncommitted."""
    case = tmp_path / name
    repo = rvi_support.repository(case)
    for rel, text in SEED.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    rvi_support.git(repo, "add", "-A")
    rvi_support.git(repo, "commit", "-q", "-m", "[SEED] Ledgers")
    epic = rvi_support.worktree(repo, "demo", "epic/demo")
    added = branch_rows or {GATE: [BRANCH_GATE], PROJECT: [BRANCH_PROJECT]}
    for rel, rows in added.items():
        _append(epic / rel, *rows)
    (epic / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (epic / "src" / "feature.py").write_text("FEATURE = 1\n", encoding="utf-8")
    rvi_support.git(epic, "add", "-A")
    rvi_support.git(epic, "commit", "-q", "-m", "[DEMO] Add feature")
    for rel, rows in (foreign_rows or {}).items():
        _append(repo / rel, *rows)
    return Landing(
        repo, epic, rvi_support.git(epic, "rev-parse", "HEAD"), _environment(case)
    )


def test_rvi_hp_05_a_landing_keeps_the_ledger_rows_of_other_epics_out_of_its_commit(
    tmp_path: Path,
) -> None:
    """[RVI-HP-05] [Tier C - Integration] a landing keeps the ledger rows of other epics out of its commit"""
    landing = _landing(
        tmp_path,
        "keep",
        branch_rows={GATE: [BRANCH_GATE, FOREIGN_A], PROJECT: [BRANCH_PROJECT]},
        foreign_rows={GATE: [FOREIGN_A, FOREIGN_B], PROJECT: [FOREIGN_C]},
    )
    old_head = landing.main_head()

    done = landing.land()

    assert done.returncode == 0, done.stderr
    assert landing.main_head() != old_head
    gate, project = landing.rows(GATE), landing.rows(PROJECT)
    for row in (BRANCH_GATE, FOREIGN_A, FOREIGN_B):
        assert gate.count(row) == 1, row
    for row in (BRANCH_PROJECT, FOREIGN_C):
        assert project.count(row) == 1, row
    # The change that is left uncommitted is the two rows that the branch lacks, and nothing is staged.
    assert sorted(landing.uncommitted_additions()) == [FOREIGN_B, FOREIGN_C]
    assert rvi_support.git(landing.repo, "diff", "--cached") == ""
    committed = landing.committed(GATE) + landing.committed(PROJECT)
    assert FOREIGN_B not in committed and FOREIGN_C not in committed
    assert FOREIGN_A in landing.committed(GATE)
    assert landing.aside_folders() == []


def test_rvi_hp_06_a_merge_of_the_base_into_the_branch_follows_the_commit_format(
    tmp_path: Path,
) -> None:
    """[RVI-HP-06] [Tier C - Integration] a merge of the base into the branch follows the commit format"""
    cases = (
        ("epic/demo_feature", "[DEMO_FEATURE] Merge main into epic/demo_feature"),
        ("epic/odd.name-2", "[ODD_NAME-2] Merge main into epic/odd.name-2"),
    )
    for index, (branch, subject) in enumerate(cases):
        case = tmp_path / f"case{index}"
        repo = rvi_support.repository(case)
        worktree = rvi_support.worktree(repo, f"branch{index}", branch)
        (worktree / "src" / "feature.py").write_text("FEATURE = 1\n", encoding="utf-8")
        rvi_support.git(worktree, "add", "-A")
        rvi_support.git(worktree, "commit", "-q", "-m", "[DEMO] Add feature")
        (repo / "src" / "other.py").write_text("OTHER = 1\n", encoding="utf-8")
        rvi_support.git(repo, "add", "-A")
        rvi_support.git(repo, "commit", "-q", "-m", "[MAIN] Newer commit")

        done = subprocess.run(
            [
                sys.executable,
                str(INTEGRATE),
                "rebase",
                "--strategy",
                "merge",
                "--base",
                "main",
                "--no-fetch",
                "--format",
                "json",
            ],
            cwd=worktree,
            env=_environment(case),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        assert done.returncode == 0, done.stderr
        assert rvi_support.git(worktree, "log", "-1", "--format=%s") == subject
        assert (
            len(
                rvi_support.git(worktree, "rev-list", "--parents", "-1", "HEAD").split()
            )
            == 3
        )


def _finished_epic(repo: Path, epic: str) -> None:
    """The epic `epic` with one task in `.devtool/features/done/`."""
    task = f"task_01_{epic}"
    folder = repo / ".devtool" / "epic" / epic
    folder.mkdir(parents=True)
    (folder / f"{epic}.md").write_text(
        f"# Epic: {epic}\n\n## Meta Data\n\n- **Epic**: `{epic}`\n"
        "- **Status**: In Progress\n- **Depends on epic**: none\n",
        encoding="utf-8",
    )
    body = (
        f'---\nid: "{task}"\nstatus: "done"\npriority: "high"\nassignee: null\n'
        f'epic: "{epic}"\ndueDate: null\ncreated: "2026-12-01T00:00:00Z"\n'
        'modified: "2026-12-01T00:00:00Z"\ncompletedAt: null\nlabels: ["feature"]\n'
        f'order: "a1"\n---\n\n# Task: {task}\n'
    )
    (folder / f"{task}.md").write_text(body, encoding="utf-8")
    done = repo / ".devtool" / "features" / "done"
    done.mkdir(parents=True, exist_ok=True)
    (done / f"{task}.md").write_text(body, encoding="utf-8")


def _archived(repo: Path) -> list[str]:
    """The epics of the repository whose finished task left `features/done/` and whose overview says `Done`."""
    names = []
    for folder in sorted((repo / ".devtool" / "epic").iterdir()):
        mirror = repo / ".devtool" / "features" / "done" / f"task_01_{folder.name}.md"
        overview = (folder / f"{folder.name}.md").read_text(encoding="utf-8")
        if not mirror.exists() and "**Status**: Done" in overview:
            names.append(folder.name)
    return names


def test_rvi_ec_07_archive_done_archives_the_epic_it_is_called_for(
    tmp_path: Path,
) -> None:
    """[RVI-EC-07] [Tier C - Integration] archive-done archives the epic it is called for"""
    ambiguous = "error: 2 epics are finished: alpha, beta. Name one with --epic-dir, or pass --all."
    both = ("alpha", "beta")
    # name, branch, arguments, the epics with a finished task, exit code, the epics that are archived
    cases: tuple[
        tuple[str, str, tuple[str, ...], tuple[str, ...], int, list[str]], ...
    ] = (
        ("on-branch", "epic/alpha", (), both, 0, ["alpha"]),
        ("ambiguous", "main", (), both, 1, []),
        ("named", "main", ("--epic-dir", "beta"), both, 0, ["beta"]),
        ("all", "main", ("--all",), both, 0, ["alpha", "beta"]),
        ("only-one", "main", (), ("alpha",), 0, ["alpha"]),
    )
    for name, branch, arguments, finished, code, archived in cases:
        case = tmp_path / name
        repo = rvi_support.repository(case)
        for epic in both:
            _finished_epic(repo, epic)
            if epic not in finished:
                (
                    repo / ".devtool" / "features" / "done" / f"task_01_{epic}.md"
                ).unlink()
        rvi_support.git(repo, "add", "-A")
        rvi_support.git(repo, "commit", "-q", "-m", "[SEED] Epics")
        if branch != "main":
            rvi_support.git(repo, "checkout", "-q", "-b", branch)

        done = subprocess.run(
            [sys.executable, "-B", str(SYNC), "archive-done", *arguments],
            cwd=repo,
            env=_environment(case),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        assert done.returncode == code, (name, done.stderr)
        assert _archived(repo) == archived, name
        if code:
            assert ambiguous in done.stderr, name
    # A name without a finished epic archives nothing and is not an error.
    case = tmp_path / "unknown"
    repo = rvi_support.repository(case)
    _finished_epic(repo, "alpha")
    done = subprocess.run(
        [sys.executable, "-B", str(SYNC), "archive-done", "--epic-dir", "gamma"],
        cwd=repo,
        env=_environment(case),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert _archived(repo) == []
    # Both options together are refused by the parser.
    together = subprocess.run(
        [
            sys.executable,
            "-B",
            str(SYNC),
            "archive-done",
            "--all",
            "--epic-dir",
            "alpha",
        ],
        cwd=repo,
        env=_environment(case),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert together.returncode == 2


def test_rvi_st_06_a_row_that_another_program_adds_during_a_landing_is_kept(
    tmp_path: Path,
) -> None:
    """[RVI-ST-06] [Tier C - Integration] a row that another program adds during a landing is kept"""
    for hook in ("post-merge", "prepare-commit-msg"):
        landing = _landing(tmp_path, hook, foreign_rows={GATE: [FOREIGN_A]})
        landing.hook(hook, f"printf '%s\\n' '{HOOK_ROW}' >> {GATE}")

        done = landing.land()

        assert done.returncode == 0, (hook, done.stderr)
        gate = landing.rows(GATE)
        for row in (BRANCH_GATE, FOREIGN_A, HOOK_ROW):
            assert gate.count(row) == 1, (hook, row)
        for row in SEED[GATE].splitlines():
            assert gate.count(row) == 1, (hook, row)
        assert landing.aside_folders() == [], hook
        assert FOREIGN_A not in landing.committed(GATE), hook


def test_rvi_st_07_a_killed_landing_loses_no_ledger_row(tmp_path: Path) -> None:
    """[RVI-ST-07] [Tier C - Integration] a killed landing loses no ledger row"""
    for spot in ("set-aside", "merge", "put-back"):
        landing = _landing(tmp_path, spot, foreign_rows={GATE: [FOREIGN_A]})
        before = landing.digest(GATE)
        old_head = landing.main_head()

        killed = landing.land(child=spot)

        assert killed.returncode == -signal.SIGKILL, (spot, killed.stderr)
        assert len(landing.aside_folders()) == 1, spot
        assert (landing.main_head() != old_head) == (spot != "set-aside"), spot
        after_kill = landing.digest(GATE)
        again = landing.land()
        assert again.returncode == 3, (spot, again.stderr)
        assert "run restore-ledgers --base main" in again.stderr, spot
        assert landing.digest(GATE) == after_kill, spot

        restored = landing.restore()

        assert restored.returncode == 0, (spot, restored.stderr)
        assert landing.aside_folders() == [], spot
        if spot == "set-aside":
            assert landing.digest(GATE) == before
        else:
            gate = landing.rows(GATE)
            for row in (BRANCH_GATE, FOREIGN_A, *SEED[GATE].splitlines()):
                assert gate.count(row) == 1, (spot, row)
        if spot == "put-back":
            assert landing.digest(GATE) == after_kill


def test_rvi_st_08_a_slot_that_is_still_used_survives_the_landing_and_goes_away_later(
    tmp_path: Path,
) -> None:
    """[RVI-ST-08] [Tier C - Integration] a slot that is still used survives the landing and goes away later"""
    # The write lock of a slot is held by another process.
    locked = _landing(tmp_path, "slot-locked")
    held_slot = rvi_support.worktree(locked.repo, "demo-slot-1", SLOT_BRANCH)
    holder = [
        sys.executable,
        "-c",
        LOCK_HOLDER,
        str(rvi_support.KIT / "scripts"),
        str(held_slot),
    ]
    with rvi_support.running(
        holder,
        tmp_path,
        env=locked.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as lock_holder:
        assert lock_holder.stdout is not None
        assert lock_holder.stdout.readline().strip() == "held"
        done = locked.land()
        assert lock_holder.stdin is not None
        lock_holder.stdin.close()
    assert done.returncode == 0, done.stderr
    preserved = json.loads(done.stdout)["pool_cleanup"]["preserved_in_use"]
    assert preserved == [
        f"{SLOT_BRANCH}: another write-mode dispatch holds this checkout"
    ]
    assert held_slot.is_dir() and _has_branch(locked.repo, SLOT_BRANCH)

    # A process works in the slot; the landing keeps it, and the cleanup after the process removes it.
    landing = _landing(tmp_path, "slot")
    slot = rvi_support.worktree(landing.repo, "demo-slot-1", SLOT_BRANCH)

    with rvi_support.running([SLEEP, "60"], slot) as proc:
        done = landing.land()
        assert done.returncode == 0, done.stderr
        preserved = json.loads(done.stdout)["pool_cleanup"]["preserved_in_use"]
        assert preserved == [f"{SLOT_BRANCH}: in use by {proc.pid} (sleep)"]
        assert slot.is_dir() and _has_branch(landing.repo, SLOT_BRANCH)

    cleanup = subprocess.run(
        [
            sys.executable,
            str(POOL),
            "cleanup",
            "--epic-dir",
            "demo",
            "--epic-slug",
            "demo",
            "--pool-size",
            "1",
            "--base",
            "main",
        ],
        cwd=landing.repo,
        env=landing.env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert cleanup.returncode == 0, cleanup.stderr
    assert not slot.exists() and not _has_branch(landing.repo, SLOT_BRANCH)


def test_rvi_ar_04_a_rejected_merge_leaves_the_ledgers_byte_for_byte(
    tmp_path: Path,
) -> None:
    """[RVI-AR-04] [Tier C - Integration] a rejected merge leaves the ledgers byte for byte"""
    landing = _landing(
        tmp_path, "rejected", foreign_rows={GATE: [FOREIGN_A], PROJECT: [FOREIGN_C]}
    )
    landing.hook("commit-msg", "exit 1")
    before = landing.snapshot()
    digests = (landing.digest(GATE), landing.digest(PROJECT))

    done = landing.land()

    assert done.returncode == 1, done.stderr
    assert landing.main_head() == before["head"]
    assert (landing.digest(GATE), landing.digest(PROJECT)) == digests
    assert landing.snapshot() == before
    assert landing.aside_folders() == []


def test_rvi_fr_06_a_failed_check_after_the_merge_puts_everything_back(
    tmp_path: Path,
) -> None:
    """[RVI-FR-06] [Tier C - Integration] a failed check after the merge puts everything back"""
    landing = _landing(
        tmp_path, "failed", foreign_rows={GATE: [FOREIGN_A], PROJECT: [FOREIGN_C]}
    )
    landing.hook(
        "post-merge",
        "echo extra > extra.txt && git add extra.txt && git commit -q -m 'Hook commit'",
    )
    old_head = landing.main_head()
    digests = (landing.digest(GATE), landing.digest(PROJECT))

    done = landing.land()

    assert done.returncode == 4, done.stderr
    assert "rolled back" in done.stderr
    assert landing.main_head() == old_head
    assert (landing.digest(GATE), landing.digest(PROJECT)) == digests
    assert landing.aside_folders() == []


def test_rvi_fr_07_land_changes_nothing_when_a_condition_for_the_ledger_rows_is_broken(
    tmp_path: Path,
) -> None:
    """[RVI-FR-07] [Tier C - Integration] land changes nothing when a condition for the ledger rows is broken"""
    foreign = f"{FOREIGN_A}\n".encode()

    def link(landing: Landing) -> None:
        outside = landing.repo.parent / "outside_ledger.md"
        outside.write_bytes((landing.repo / GATE).read_bytes() + foreign)
        (landing.repo / GATE).unlink()
        (landing.repo / GATE).symlink_to(outside)

    def stage(landing: Landing) -> None:
        _append(landing.repo / GATE, FOREIGN_A)
        rvi_support.git(landing.repo, "add", GATE)

    def another_file(landing: Landing) -> None:
        _append(landing.repo / GATE, FOREIGN_A)
        (landing.repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")

    def left_over(landing: Landing) -> None:
        _append(landing.repo / GATE, FOREIGN_A)
        (landing.aside_root() / "20260101T000000-1").mkdir(parents=True)

    def edit(change: Callable[[bytes], bytes]) -> Callable[[Landing], None]:
        return lambda landing: _edit(landing.repo / GATE, change)

    situations: tuple[tuple[str, Callable[[Landing], None], str], ...] = (
        (
            "changed",
            edit(lambda data: data.replace(b"seed", b"seeX") + foreign),
            "was changed, moved or deleted",
        ),
        (
            "deleted",
            edit(lambda data: data.replace(b"| 1 | seed |\n", b"") + foreign),
            "was changed, moved or deleted",
        ),
        ("staged", stage, "has staged changes"),
        ("link", link, "is not a regular file"),
        (
            "cr",
            edit(lambda data: (data + foreign).replace(b"\n", b"\r\n")),
            "has CR line ends",
        ),
        (
            "bom",
            edit(lambda data: b"\xef\xbb\xbf" + data + foreign),
            "starts with a byte order mark",
        ),
        ("utf8", edit(lambda data: data + b"\xff\xfe foreign row\n"), "is not UTF-8"),
        ("nul", edit(lambda data: data + b"foreign\x00row\n"), "contains a NUL byte"),
        (
            "no-break",
            edit(lambda data: data + foreign.rstrip(b"\n")),
            "has no final line break",
        ),
        ("another-file", another_file, "is not a ledger"),
        ("left-over", left_over, "run restore-ledgers"),
    )
    for name, prepare, message in situations:
        landing = _landing(tmp_path, name)
        prepare(landing)
        before = landing.snapshot()

        done = landing.land()

        assert done.returncode == 3, (name, done.stderr)
        assert message in done.stderr, (name, done.stderr)
        assert landing.snapshot() == before, name
    # A landing that finds a set-aside without a manifest refuses; `restore-ledgers` deletes the folder.
    assert landing.restore().returncode == 0
    assert landing.aside_folders() == []

    # Another process holds one of the two locks of the ledgers.
    for lock in (".devtool/.memory.lock", ".devtool/state/gate_ledger.jsonl"):
        landing = _landing(tmp_path, f"lock-{Path(lock).name}")
        _append(landing.repo / GATE, FOREIGN_A)
        holder = landing.repo / lock
        holder.parent.mkdir(parents=True, exist_ok=True)
        with holder.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            before = landing.snapshot()

            done = landing.land(child="short-lock")

        assert done.returncode == 3, (lock, done.stderr)
        assert f"another command holds {lock}" in done.stderr, (lock, done.stderr)
        assert landing.snapshot() == before, lock
        assert landing.aside_folders() == [], lock


def test_rvi_fr_08_rows_that_cannot_be_put_back_are_reported_and_kept(
    tmp_path: Path,
) -> None:
    """[RVI-FR-08] [Tier C - Integration] rows that cannot be put back are reported and kept"""
    damages = (
        ("nul", f"printf '\\000' >> {GATE}", "contains a NUL byte"),
        (
            "staged",
            "echo x > staged.txt && git add staged.txt",
            "has staged changes",
        ),
    )
    for name, body, reason in damages:
        landing = _landing(tmp_path, name, foreign_rows={GATE: [FOREIGN_A]})
        original = landing.digest(GATE)
        landing.hook("post-merge", body)

        done = landing.land()

        assert done.returncode == 0, (name, done.stderr)
        folders = landing.aside_folders()
        assert len(folders) == 1, name
        warnings = json.loads(done.stdout)["warnings"]
        warning = next((w for w in warnings if str(folders[0]) in w), "")
        assert "run restore-ledgers" in warning, (name, warnings)
        assert reason in warning, (name, warning)
        saved = [p for p in folders[0].iterdir() if p.name != "manifest.json"]
        assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in saved] == [original]
        assert (folders[0] / "manifest.json").is_file()

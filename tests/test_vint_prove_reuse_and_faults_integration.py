"""Receipt reuse, precondition refusals, probe handling, crash safety, ad hoc mode and the CLI.

Every repository lives in `tmp_path`. The commands under proof are shell built-ins and
`python3 -m pytest` on files of the fixture, so no other toolchain is needed. A worktree
that was created and removed again leaves one trace, the modification time of
`<repo>/.git/worktrees`; the tests compare it to prove that no worktree was created.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from typing import Any

import pytest

import vint_support as support
from test_vint_prove_classification_integration import (
    CALC_SRC,
    INLINE_SRC,
    RECEIPT_KEYS,
    REAL_TEST,
    Proof,
    calc_task,
    verdict,
    worktree_paths,
)

BIN = support.KIT_ROOT / "bin" / "d3nexus"
FAST_ROW = "test -f src/calc.py"
BLOCKED_KEYS = RECEIPT_KEYS | {"blocked_reason"}
MEASURE_KEYS = {
    "schema",
    "head_sha",
    "merge_base_sha",
    "command",
    "status",
    "detail",
    "control_exit",
    "revert_exit",
    "control_seconds",
    "revert_seconds",
    "cache_seed",
    "cache_mounts",
    "revert_set_size",
    "control_compiling",
    "revert_compiling",
    "proof_worktree_apparent_bytes",
    "free_bytes_before",
    "free_bytes_after_runs",
    "free_bytes_after_cleanup",
    "worktree_removed",
}
CRASH_RUNNER = """\
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import prove_epic_tests

marker = Path(sys.argv[2])


def broken_revert(worktree, plan):
    marker.write_text(str(Path(worktree).is_dir()), encoding="utf-8")
    raise OSError(28, "No space left on device")


prove_epic_tests.proof_revert.apply_revert = broken_revert
sys.exit(prove_epic_tests.main(sys.argv[3:]))
"""


def cached_verdict(**counts: int | str) -> str:
    return verdict(**counts).replace("cached=no", "cached=yes")


def receipt_row(status: str, detail: str = "") -> dict[str, object]:
    return {
        "task": "task_01_calc",
        "row": "V1",
        "command": FAST_ROW,
        "status": status,
        "detail": detail,
        "control_exit": 0,
        "revert_exit": 1,
        "matches_red_expect": True,
        "control_seconds": 0.1,
        "revert_seconds": 0.1,
        "output_tail": [],
    }


def fast_task(**kwargs: Any) -> support.FixtureTask:
    return calc_task(FAST_ROW, expect="exit 1", **kwargs)


def build_epic(
    tmp_path: Path,
    tasks: Sequence[support.FixtureTask] | None = None,
    *,
    base_files: Mapping[str, str] | None = None,
    registry: Mapping[str, object] | None = None,
) -> support.FixtureEpic:
    return support.make_fixture_epic(
        tmp_path,
        base_files=base_files or {"README.md": "demo\n"},
        tasks=tasks or [fast_task()],
        registry=registry,
    )


def script_env(tmp_path: Path, env: Mapping[str, str] | None = None) -> dict[str, str]:
    return {"D3NEXUS_CACHE_ROOT": str(tmp_path / "cache"), **(env or {})}


def prove(
    epic: support.FixtureEpic,
    tmp_path: Path,
    *extra: str,
    env: Mapping[str, str] | None = None,
) -> Proof:
    done = support.run_script(
        "prove_epic_tests.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        *extra,
        cwd=epic.worktree,
        env=script_env(tmp_path, env),
    )
    return Proof(epic, done)


def run_adhoc(
    tmp_path: Path, *args: str, cwd: Path, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "prove_epic_tests.py", *args, cwd=cwd, env=script_env(tmp_path, env)
    )


def registry_stamp(repo: Path) -> int:
    """Changes whenever a worktree is registered or removed, even when it is gone again."""
    return (repo / ".git" / "worktrees").stat().st_mtime_ns


def proof_dirs(repo: Path) -> list[Path]:
    return sorted((repo / ".worktrees").glob("*-proof"))


def assert_no_proof_worktree(repo: Path) -> None:
    assert not proof_dirs(repo)
    assert not [p for p in worktree_paths(repo) if p.endswith("-proof")]


def all_strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from all_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from all_strings(item)


def test_vint_hp_02_metadata_only_commit_reuses_the_receipt_without_a_worktree(
    tmp_path: Path,
) -> None:
    """[VINT-HP-02] [Tier C - Integration] A metadata-only commit reuses the receipt without creating a worktree."""
    epic = build_epic(tmp_path)
    first = prove(epic, tmp_path)
    assert first.done.returncode == 0, first.done.stderr
    support.commit(
        epic.worktree,
        "[DEMO] Record the review",
        {".devtool/epic/demo/review_results.md": "Verdict: PASS\n"},
    )
    receipt_bytes = first.receipt_path.read_bytes()
    receipt_stamp = first.receipt_path.stat().st_mtime_ns
    stamp = registry_stamp(epic.repo)

    again = prove(epic, tmp_path)

    assert again.done.returncode == 0, again.done.stderr
    assert again.lines == ["task_01_calc V1 PROVEN", cached_verdict(proven=1)]
    assert first.lines == ["task_01_calc V1 PROVEN", verdict(proven=1)]
    assert again.receipt_path.read_bytes() == receipt_bytes
    assert again.receipt_path.stat().st_mtime_ns == receipt_stamp
    assert registry_stamp(epic.repo) == stamp
    assert_no_proof_worktree(epic.repo)


def test_vint_hp_02_no_cache_flag_skips_the_reuse_step(tmp_path: Path) -> None:
    """[VINT-HP-02] [Tier C - Integration] `--no-cache` proves again although the receipt still matches."""
    epic = build_epic(tmp_path)
    assert prove(epic, tmp_path).done.returncode == 0
    stamp = registry_stamp(epic.repo)

    again = prove(epic, tmp_path, "--no-cache")

    assert again.done.returncode == 0, again.done.stderr
    assert again.lines[-1] == verdict(proven=1)
    assert registry_stamp(epic.repo) != stamp
    assert_no_proof_worktree(epic.repo)


@pytest.mark.parametrize(
    ("mode", "code"), [("enforce", 1), ("report", 0)], ids=["enforce", "report"]
)
def test_vint_hp_02_reused_failing_receipt_exits_by_the_mode_in_force_now(
    tmp_path: Path, mode: str, code: int
) -> None:
    """[VINT-HP-02] [Tier C - Integration] A reused receipt is replayed with the current mode and exits by the fresh-run rule."""
    epic = build_epic(tmp_path, registry={"verification_integrity": mode})
    path = support.write_proof_receipt(
        epic.worktree,
        status="FAIL",
        rows=[receipt_row("NOT_PROVEN", "passes without the change")],
        epic_dir="demo",
    )
    receipt_bytes = path.read_bytes()
    stamp = registry_stamp(epic.repo)

    proof = prove(epic, tmp_path)

    assert proof.done.returncode == code, proof.done.stderr
    assert proof.lines == [
        "task_01_calc V1 NOT_PROVEN passes without the change",
        cached_verdict(status="FAIL", mode=mode, not_proven=1),
    ]
    assert path.read_bytes() == receipt_bytes
    assert registry_stamp(epic.repo) == stamp


IGNORED_RECEIPTS = [
    pytest.param(lambda r: {**r, "status": "BLOCKED"}, id="blocked-status"),
    pytest.param(
        lambda r: {**r, "rows": [receipt_row("BLOCKED", "control failed: exit 127")]},
        id="blocked-row",
    ),
    pytest.param(lambda r: {**r, "code_tree_sha": "0" * 64}, id="code-tree"),
    pytest.param(lambda r: {**r, "merge_base_sha": "0" * 40}, id="merge-base"),
    pytest.param(lambda r: {**r, "rows_digest": "0" * 64}, id="rows-digest"),
    pytest.param(lambda r: {**r, "schema": 2}, id="schema"),
    pytest.param(lambda r: {**r, "rows": [{"task": "task_01_calc"}]}, id="bad-row"),
    pytest.param(lambda r: "{not json", id="not-json"),
    pytest.param(lambda r: [], id="not-an-object"),
]


@pytest.mark.parametrize("mutate", IGNORED_RECEIPTS)
def test_vint_st_07_receipt_that_does_not_qualify_is_computed_again(
    tmp_path: Path, mutate: Callable[[dict[str, Any]], Any]
) -> None:
    """[VINT-ST-07] [Tier C - Integration] A blocked, corrupt or mismatching receipt is ignored and the proof runs again."""
    epic = build_epic(tmp_path)
    path = support.write_proof_receipt(
        epic.worktree, rows=[receipt_row("PROVEN", "stale")], epic_dir="demo"
    )
    changed = mutate(json.loads(path.read_text(encoding="utf-8")))
    path.write_text(
        changed if isinstance(changed, str) else json.dumps(changed), encoding="utf-8"
    )

    proof = prove(epic, tmp_path)

    assert proof.done.returncode == 0, proof.done.stderr
    assert proof.lines == ["task_01_calc V1 PROVEN", verdict(proven=1)]
    assert proof.receipt["status"] == "PASS"
    assert proof.receipt["rows"][0]["detail"] == ""


def test_vint_st_07_blocked_receipt_is_never_reused(tmp_path: Path) -> None:
    """[VINT-ST-07] [Tier C - Integration] A blocked receipt is never reused."""
    epic = build_epic(tmp_path)
    (epic.worktree / "src" / "calc.py").write_text(CALC_SRC + "# draft\n", "utf-8")
    refused = prove(epic, tmp_path)
    assert refused.done.returncode == 1, refused.done.stderr
    assert refused.receipt["status"] == "BLOCKED"
    support.git(epic.worktree, "checkout", "--", "src/calc.py")

    again = prove(epic, tmp_path)

    assert again.done.returncode == 0, again.done.stderr
    assert "status=PASS" in again.lines[-1]
    assert again.lines[-1] == verdict(proven=1)
    assert again.receipt["status"] == "PASS"
    for key in ("code_tree_sha", "merge_base_sha", "rows_digest"):
        assert again.receipt[key] == refused.receipt[key], key


@pytest.mark.parametrize("prior", [False, True], ids=["no-receipt", "stale-receipt"])
def test_vint_fr_05_exception_during_the_runs_removes_the_worktree_and_writes_no_receipt(
    tmp_path: Path, prior: bool
) -> None:
    """[VINT-FR-05] [Tier C - Integration] An exception during the runs still removes the worktree and writes no receipt."""
    epic = build_epic(tmp_path)
    path = epic.worktree / support.RECEIPT_PATH
    if prior:
        support.write_proof_receipt(
            epic.worktree, epic_dir="demo", rows_digest="0" * 64
        )
    before = path.read_bytes() if prior else None
    runner = tmp_path / "crash_runner.py"
    runner.write_text(CRASH_RUNNER, encoding="utf-8")
    marker = tmp_path / "worktree_existed.txt"

    done = subprocess.run(
        [
            sys.executable,
            str(runner),
            str(support.DI_SCRIPTS),
            str(marker),
            "--epic-dir",
            "demo",
            "--base",
            "main",
        ],
        cwd=epic.worktree,
        env={**os.environ, **support.GIT_ENV, **script_env(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode != 0
    assert "OSError" in done.stderr
    assert marker.read_text(encoding="utf-8") == "True", "the revert step did not run"
    assert_no_proof_worktree(epic.repo)
    assert (path.read_bytes() if path.exists() else None) == before


def test_vint_fr_06_dirty_candidate_worktree_is_refused(tmp_path: Path) -> None:
    """[VINT-FR-06] [Tier C - Integration] A dirty candidate worktree is refused."""
    epic = build_epic(tmp_path)
    (epic.worktree / "src" / "calc.py").write_text(CALC_SRC + "# draft\n", "utf-8")
    stamp = registry_stamp(epic.repo)

    proof = prove(epic, tmp_path)

    assert proof.done.returncode == 1, proof.done.stderr
    assert "status=BLOCKED" in proof.lines[-1]
    assert "working tree not clean" in proof.done.stdout
    assert proof.lines == [
        "- - BLOCKED working tree not clean",
        verdict(status="BLOCKED"),
    ]
    assert registry_stamp(epic.repo) == stamp
    assert_no_proof_worktree(epic.repo)
    receipt = proof.receipt
    assert set(receipt) == BLOCKED_KEYS
    assert (receipt["status"], receipt["rows"]) == ("BLOCKED", [])
    assert receipt["blocked_reason"] == "working tree not clean"
    assert receipt["head_sha"] == support.git(epic.worktree, "rev-parse", "HEAD")


def _modify(worktree: Path) -> None:
    (worktree / "src" / "calc.py").write_text(CALC_SRC + "# draft\n", "utf-8")


def _add_untracked(worktree: Path) -> None:
    (worktree / "scratch.txt").write_text("notes\n", encoding="utf-8")


def _delete(worktree: Path) -> None:
    (worktree / "README.md").unlink()


def _rename_staged(worktree: Path) -> None:
    support.git(worktree, "mv", "src/calc.py", "src/calc_renamed.py")


@pytest.mark.parametrize(
    "dirty",
    [_modify, _add_untracked, _delete, _rename_staged],
    ids=lambda f: f.__name__,
)
def test_vint_fr_06_every_kind_of_uncommitted_entry_makes_the_tree_dirty(
    tmp_path: Path, dirty: Callable[[Path], None]
) -> None:
    """[VINT-FR-06] [Tier C - Integration] Modified, untracked, deleted and renamed entries all refuse the candidate."""
    epic = build_epic(tmp_path)
    dirty(epic.worktree)

    proof = prove(epic, tmp_path)

    assert proof.done.returncode == 1, proof.done.stderr
    assert proof.lines[0] == "- - BLOCKED working tree not clean"
    assert_no_proof_worktree(epic.repo)


def test_vint_fr_06_lifecycle_and_receipt_entries_do_not_make_the_tree_dirty(
    tmp_path: Path,
) -> None:
    """[VINT-FR-06] [Tier C - Integration] Entries under `.devtool/` and `build/quality/` are not uncommitted changes."""
    epic = build_epic(
        tmp_path, base_files={"README.md": "demo\n", ".gitignore": ".worktrees/\n"}
    )
    support.write_files(epic.worktree, {".devtool/scratch.md": "notes\n"})
    first = prove(epic, tmp_path)
    assert first.done.returncode == 0, first.done.stderr

    again = prove(epic, tmp_path)

    status = support.git(
        epic.worktree, "status", "--porcelain", "--untracked-files=all"
    )
    assert status.splitlines() == [
        "?? .devtool/scratch.md",
        "?? build/quality/negative_proof.json",
    ]
    assert again.done.returncode == 0, again.done.stderr
    assert again.lines[-1] == cached_verdict(proven=1)


@pytest.mark.parametrize(("mode", "code"), [("enforce", 1), ("report", 0)])
def test_vint_fr_06_refused_candidate_exits_by_the_mode(
    tmp_path: Path, mode: str, code: int
) -> None:
    """[VINT-FR-06] [Tier C - Integration] A refused candidate exits 1, or 0 in report mode."""
    epic = build_epic(tmp_path, registry={"verification_integrity": mode})
    _add_untracked(epic.worktree)

    proof = prove(epic, tmp_path)

    assert proof.done.returncode == code, proof.done.stderr
    assert proof.lines[-1] == verdict(status="BLOCKED", mode=mode)


def test_vint_disk_budget_block_yields_a_blocked_receipt_without_a_worktree(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] A blocked disk budget refuses the proof before any command runs."""
    ran = tmp_path / "ran.log"
    command = f"echo ran >> {shlex.quote(str(ran))} && test -f src/calc.py"
    epic = build_epic(tmp_path, [calc_task(command, expect="exit 1")])
    stamp = registry_stamp(epic.repo)

    proof = prove(epic, tmp_path, env={"D3NEXUS_DISK_MIN_GB": "1000000000"})

    assert proof.done.returncode == 1, proof.done.stderr
    assert proof.lines == ["- - BLOCKED disk budget", verdict(status="BLOCKED")]
    assert not ran.exists()
    assert registry_stamp(epic.repo) == stamp
    receipt = proof.receipt
    assert set(receipt) == BLOCKED_KEYS
    assert (receipt["status"], receipt["rows"]) == ("BLOCKED", [])
    assert receipt["blocked_reason"] == "disk budget"


def test_vint_fr_07_failed_state_probe_blocks_every_row_of_that_stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """[VINT-FR-07] [Tier C - Integration] A failed state probe blocks every row of that stack."""
    revert = support.load_script_module("proof_revert")
    proof_mod = support.load_script_module("prove_epic_tests")
    log = tmp_path / "runs.log"
    quoted = shlex.quote(str(log))
    task = support.FixtureTask(
        stem="task_01_calc",
        allowed=("src/calc.py",),
        rows=(
            ("V1", "RED", f"echo one >> {quoted} && test -f src/calc.py", "exit 1", ""),
            ("V2", "RED", f"echo two >> {quoted} && test -f src/calc.py", "exit 1", ""),
        ),
        files={"src/calc.py": CALC_SRC},
    )
    epic = build_epic(tmp_path, [task])
    calc_present_at_probe: list[bool] = []

    def failing_probe(worktree: Path) -> str | None:
        calc_present_at_probe.append((worktree / "src" / "calc.py").exists())
        done = subprocess.run(
            ["sh", "-c", "echo broken state; exit 1"],
            cwd=worktree,
            capture_output=True,
            text=True,
            check=False,
        )
        return done.stdout.strip() if done.returncode else None

    monkeypatch.setitem(revert.STATE_PROBES, "fake", failing_probe)
    monkeypatch.setitem(revert.PROBE_PROGRAMS, "fake", ("test",))
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.chdir(epic.worktree)

    code = proof_mod.main(["--epic-dir", "demo", "--base", "main"])

    lines = capsys.readouterr().out.splitlines()
    assert code == 1
    assert lines == [
        "task_01_calc V1 BLOCKED revert state invalid",
        "task_01_calc V2 BLOCKED revert state invalid",
        verdict(status="BLOCKED", blocked=2),
    ]
    assert log.read_text(encoding="utf-8").split() == ["one", "two"]
    assert calc_present_at_probe == [False]
    rows = json.loads((epic.worktree / support.RECEIPT_PATH).read_text("utf-8"))["rows"]
    assert [row["control_exit"] for row in rows] == [0, 0]
    assert [row["revert_exit"] for row in rows] == [None, None]
    assert [row["output_tail"] for row in rows] == [["broken state"]] * 2
    assert_no_proof_worktree(epic.repo)


def test_vint_adhoc_proves_one_command_and_writes_no_receipt(tmp_path: Path) -> None:
    """[Tier C - Integration] Ad hoc mode proves one command from another directory, ignores the receipt and writes none."""
    epic = build_epic(tmp_path)
    receipt = support.write_proof_receipt(
        epic.worktree, rows=[receipt_row("PROVEN")], epic_dir="demo"
    )
    receipt_bytes = receipt.read_bytes()
    stamp = registry_stamp(epic.repo)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    done = run_adhoc(
        tmp_path,
        "--command",
        FAST_ROW,
        "--base",
        "main",
        "--repo",
        str(epic.worktree),
        cwd=elsewhere,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "adhoc C1 PROVEN",
        verdict(mode="adhoc", proven=1),
    ]
    assert receipt.read_bytes() == receipt_bytes
    assert registry_stamp(epic.repo) != stamp
    assert_no_proof_worktree(epic.repo)

    receipt.unlink()
    run_adhoc(tmp_path, "--command", FAST_ROW, "--base", "main", cwd=epic.worktree)
    assert not receipt.exists()


def test_vint_adhoc_measure_out_records_the_run_without_an_absolute_path(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] `--measure-out` writes the measurement of the control and revert runs."""
    epic = build_epic(tmp_path)
    command = (
        'echo "   Compiling cart v0.1.0"; test -f src/calc.py || '
        '{ echo "   Compiling serde v1.0.219"; echo "Compiling nothing"; false; }'
    )

    done = run_adhoc(
        tmp_path,
        "--command",
        command,
        "--base",
        "main",
        "--measure-out",
        "out/nested/measure.json",
        cwd=epic.worktree,
    )

    assert done.returncode == 0, done.stderr
    measure = json.loads(
        (epic.worktree / "out" / "nested" / "measure.json").read_text("utf-8")
    )
    assert set(measure) == MEASURE_KEYS
    assert measure["schema"] == 1
    assert measure["head_sha"] == support.git(epic.worktree, "rev-parse", "HEAD")
    assert measure["merge_base_sha"] == support.git(epic.worktree, "rev-parse", "main")
    assert (measure["command"], measure["status"], measure["detail"]) == (
        command,
        "PROVEN",
        "",
    )
    assert (measure["control_exit"], measure["revert_exit"]) == (0, 1)
    assert measure["control_seconds"] >= 0 and measure["revert_seconds"] >= 0
    assert measure["cache_seed"] in ("seeded", "cold")
    assert isinstance(measure["cache_mounts"], list)
    assert measure["revert_set_size"] == 1
    assert measure["control_compiling"] == ["cart"]
    assert measure["revert_compiling"] == ["cart", "serde"]
    assert measure["proof_worktree_apparent_bytes"] > 0
    for key in (
        "free_bytes_before",
        "free_bytes_after_runs",
        "free_bytes_after_cleanup",
    ):
        assert measure[key] > 0, key
    assert measure["worktree_removed"] is True
    assert not [
        text
        for text in all_strings(measure)
        if text.startswith("/") or str(tmp_path) in text
    ]
    assert_no_proof_worktree(epic.repo)


ADHOC_OUTCOMES = [
    pytest.param(FAST_ROW, None, 0, "adhoc C1 PROVEN", {"proven": 1}, id="proven"),
    pytest.param(
        "true",
        None,
        1,
        "adhoc C1 NOT_PROVEN passes without the change",
        {"status": "FAIL", "not_proven": 1},
        id="not-proven",
    ),
    pytest.param(
        "false",
        None,
        1,
        "adhoc C1 BLOCKED control failed: exit 1",
        {"status": "BLOCKED", "blocked": 1},
        id="blocked",
    ),
    pytest.param(
        "python3 -m pytest -q src/calc.py::test_add_inline",
        {"src/calc.py": INLINE_SRC, "tests/test_calc.py": REAL_TEST},
        1,
        "adhoc C1 UNPROVABLE tests removed with the code",
        {"status": "FAIL", "unprovable": 1},
        id="unprovable",
    ),
]


@pytest.mark.parametrize(("command", "files", "code", "line", "counts"), ADHOC_OUTCOMES)
def test_vint_adhoc_exits_0_only_for_a_proven_row(
    tmp_path: Path,
    command: str,
    files: Mapping[str, str] | None,
    code: int,
    line: str,
    counts: Mapping[str, int | str],
) -> None:
    """[Tier C - Integration] Ad hoc mode exits 0 for a proven row and 1 for every other status."""
    epic = build_epic(tmp_path, [calc_task("true", files=files)])

    done = run_adhoc(
        tmp_path, "--command", command, "--base", "main", cwd=epic.worktree
    )

    assert done.returncode == code, done.stderr
    assert done.stdout.splitlines() == [line, verdict(mode="adhoc", **counts)]
    assert not (epic.worktree / support.RECEIPT_PATH).exists()


def test_vint_adhoc_blocked_disk_budget_writes_no_measurement(tmp_path: Path) -> None:
    """[Tier C - Integration] A blocked disk budget stops ad hoc mode before a worktree exists."""
    epic = build_epic(tmp_path)
    stamp = registry_stamp(epic.repo)

    done = run_adhoc(
        tmp_path,
        "--command",
        FAST_ROW,
        "--base",
        "main",
        "--measure-out",
        "measure.json",
        cwd=epic.worktree,
        env={"D3NEXUS_DISK_MIN_GB": "1000000000"},
    )

    assert done.returncode == 1, done.stderr
    assert done.stdout.splitlines() == [
        "adhoc C1 BLOCKED disk budget",
        verdict(status="BLOCKED", mode="adhoc", blocked=1),
    ]
    assert not (epic.worktree / "measure.json").exists()
    assert registry_stamp(epic.repo) == stamp


def test_vint_adhoc_dirty_source_warns_and_proves_head(tmp_path: Path) -> None:
    """[Tier C - Integration] A dirty source prints a warning on stderr and the proof continues."""
    epic = build_epic(tmp_path)
    _add_untracked(epic.worktree)

    done = run_adhoc(
        tmp_path, "--command", FAST_ROW, "--base", "main", cwd=epic.worktree
    )

    assert done.returncode == 0, done.stderr
    assert "warning: working tree not clean; proving HEAD" in done.stderr.splitlines()
    assert done.stdout.splitlines() == [
        "adhoc C1 PROVEN",
        verdict(mode="adhoc", proven=1),
    ]


@pytest.mark.parametrize(
    ("with_measure_out", "code"), [(True, 1), (False, 0)], ids=["measured", "plain"]
)
def test_vint_adhoc_measured_run_exits_1_when_the_worktree_is_still_there(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    with_measure_out: bool,
    code: int,
) -> None:
    """[Tier C - Integration] With `--measure-out`, a proof worktree that survives the cleanup fails the run."""
    workspace_mod = support.load_script_module("proof_workspace")
    proof_mod = support.load_script_module("prove_epic_tests")
    real = workspace_mod.proof_worktree

    @contextmanager
    def leaky(source_wt: Path, name: str) -> Iterator[Any]:
        with real(source_wt, name) as workspace:
            yield workspace
        workspace.path.mkdir()

    epic = build_epic(tmp_path)
    out = tmp_path / "measure.json"
    extra = ["--measure-out", str(out)] if with_measure_out else []
    monkeypatch.setattr(workspace_mod, "proof_worktree", leaky)
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.chdir(epic.worktree)

    result = proof_mod.main(["--command", FAST_ROW, "--base", "main", *extra])

    assert result == code
    assert capsys.readouterr().out.splitlines()[0] == "adhoc C1 PROVEN"
    if with_measure_out:
        assert json.loads(out.read_text(encoding="utf-8"))["worktree_removed"] is False
    else:
        assert not out.exists()


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(("--base", "main"), id="no-target"),
        pytest.param(
            ("--epic-dir", "demo", "--command", "true", "--base", "main"),
            id="both-targets",
        ),
        pytest.param(
            ("--epic-dir", "demo", "--base", "main", "--measure-out", "m.json"),
            id="measure-out-in-epic-mode",
        ),
        pytest.param(
            ("--epic-dir", "demo", "--base", "main", "--repo", "."),
            id="repo-in-epic-mode",
        ),
        pytest.param(
            ("--command", "true", "--base", "main", "--repo", "missing"),
            id="repo-is-not-a-directory",
        ),
    ],
)
def test_vint_usage_errors_of_the_two_modes_exit_2(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    """[Tier C - Integration] A missing target, both targets or a flag of the other mode exits 2 and proves nothing."""
    epic = build_epic(tmp_path)
    stamp = registry_stamp(epic.repo)

    done = run_adhoc(tmp_path, *args, cwd=epic.worktree)

    assert done.returncode == 2
    assert not (epic.worktree / support.RECEIPT_PATH).exists()
    assert registry_stamp(epic.repo) == stamp


def test_vint_cli_prove_tests_dispatches_to_the_script(tmp_path: Path) -> None:
    """[Tier C - Integration] `d3nexus prove-tests` runs the script with the given arguments."""
    epic = build_epic(tmp_path)

    done = subprocess.run(
        [
            sys.executable,
            str(BIN),
            "prove-tests",
            "--epic-dir",
            "demo",
            "--base",
            "main",
        ],
        cwd=epic.worktree,
        env={**os.environ, **support.GIT_ENV, **script_env(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["task_01_calc V1 PROVEN", verdict(proven=1)]


def test_vint_cli_prove_tests_help_names_both_modes() -> None:
    """[Tier C - Integration] `d3nexus prove-tests --help` exits 0 and lists the flags of both modes."""
    done = subprocess.run(
        [sys.executable, str(BIN), "prove-tests", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    for flag in (
        "--epic-dir",
        "--command",
        "--base",
        "--row-timeout",
        "--no-cache",
        "--repo",
        "--measure-out",
    ):
        assert flag in done.stdout, flag


def test_vint_cli_subcommands_stay_in_alphabetical_order() -> None:
    """[Tier C - Integration] `prove-tests` maps to the script and sits in alphabetical position."""
    loader = SourceFileLoader("d3nexus_cli", str(BIN))
    spec = spec_from_loader("d3nexus_cli", loader)
    assert spec is not None
    cli = module_from_spec(spec)
    loader.exec_module(cli)

    names = list(cli.SUBCOMMANDS)

    assert names == sorted(names)
    script = cli.SUBCOMMANDS["prove-tests"]
    assert script == "skills/dev-implementation/resources/scripts/prove_epic_tests.py"
    assert (cli.KIT_ROOT / script).is_file()

"""Task 01 of gate_parity_round2: `d3nexus base-gate` runs, shows and stores the result of the final profile on the base code."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import gpr_support
import vint_support

PASS_LINE = "BASE_GATE: PASS"
RED_TEST_LINE = "BASE_GATE: RED python:test"
WAITING = "base-gate: waiting for a run of the same code"
DAY = 24 * 3600


def _gate(
    tmp_path: Path, cwd: Path, mode: str, *args: str, **overrides: str | None
) -> subprocess.CompletedProcess[str]:
    """`base_gate.py <mode> --base main <args>` in `cwd`."""
    return gpr_support.run(
        tmp_path,
        cwd,
        gpr_support.BASE_GATE,
        mode,
        "--base",
        "main",
        *args,
        **overrides,
    )


def _counting(counter: Path, extra: str = "") -> list[str]:
    """A check that appends one line to `counter`, runs `extra` and passes."""
    return gpr_support.check(
        f"import pathlib\n"
        f"with pathlib.Path({str(counter)!r}).open('a') as handle:\n"
        f"    handle.write('run\\n')\n{extra}"
    )


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _first_line(proc: subprocess.Popen[str], limit: float = 60) -> str:
    """The first line of stderr; a timer ends the process by its own handle when none comes."""
    assert proc.stderr is not None
    timer = threading.Timer(limit, proc.kill)
    timer.start()
    try:
        return proc.stderr.readline().strip()
    finally:
        timer.cancel()


def _read(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_gpr_hp_01_the_base_is_tested_once_and_the_result_is_reused(
    tmp_path: Path,
) -> None:
    """[GPR-HP-01] [Tier C - Integration] the base is tested once and the result is reused"""
    counter = tmp_path / "counter.txt"
    repo = vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"test": _counting(counter)})
    )

    first = _gate(tmp_path, repo, "run")
    second = _gate(tmp_path, repo, "run")

    for proc in (first, second):
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout == f"{PASS_LINE}\n"
    assert _lines(counter) == ["run"]
    files = gpr_support.stored(repo)
    assert len(files) == 1
    data = _read(files[0])
    assert data["verdict"] == "PASS"
    assert data["red"] == []
    assert data["source"] == "run"
    assert data["base_sha"] == vint_support.git(repo, "rev-parse", "main")


def test_gpr_ec_01_a_stored_result_that_cannot_be_trusted_counts_as_unknown(
    tmp_path: Path,
) -> None:
    """[GPR-EC-01] [Tier C - Integration] a stored result that cannot be trusted counts as unknown"""
    repo = vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"test": gpr_support.check("pass")})
    )
    kit = json.loads((gpr_support.KIT_ROOT / "plugin.json").read_text("utf-8"))
    not_recent = "BASE_GATE: UNKNOWN (the stored result is not from the last 7 days)"
    cases = [
        ("finished_at", time.time() - 8 * DAY, not_recent),
        ("finished_at", time.time() + 3600, not_recent),
        (
            "kit_version",
            "0.0.1",
            "BASE_GATE: UNKNOWN (stored by kit 0.0.1, the running kit is "
            f"{kit['version']})",
        ),
        (None, None, "BASE_GATE: UNKNOWN (the stored result is unreadable)"),
    ]

    for key, value, expected in cases:
        path = gpr_support.put_state(repo)
        if key is None:
            path.write_text("not json", encoding="utf-8")
        else:
            data = _read(path)
            data[key] = value
            path.write_text(json.dumps(data), encoding="utf-8")

        proc = _gate(tmp_path, repo, "show")

        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[0] == expected


def test_gpr_st_01_a_red_result_stays_until_the_code_changes_or_a_forced_run_replaces_it(
    tmp_path: Path,
) -> None:
    """[GPR-ST-01] [Tier C - Integration] a red result stays until the code changes or a forced run replaces it"""
    flag = tmp_path / "flag"
    failing = gpr_support.check(
        f"import pathlib, sys\nsys.exit(0 if pathlib.Path({str(flag)!r}).exists() else 1)"
    )
    repo = vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"test": failing})
    )

    first = _gate(tmp_path, repo, "run")
    vint_support.commit(repo, "[DEMO] Add notes", {".devtool/notes.md": "notes\n"})
    shown = _gate(tmp_path, repo, "show")
    flag.write_text("up", encoding="utf-8")
    again = _gate(tmp_path, repo, "run")
    forced = _gate(tmp_path, repo, "run", "--force")
    vint_support.commit(repo, "[DEMO] Change code", {"src/app.py": "VALUE = 2\n"})
    last = _gate(tmp_path, repo, "show")

    for proc in (first, shown, again):
        assert proc.returncode == 1, proc.stdout + proc.stderr
        assert proc.stdout.splitlines()[0] == RED_TEST_LINE
    assert forced.returncode == 0, forced.stdout + forced.stderr
    assert forced.stdout.splitlines()[0] == PASS_LINE
    assert last.returncode == 0, last.stdout + last.stderr
    assert (
        last.stdout.splitlines()[0]
        == "BASE_GATE: UNKNOWN (no stored result for this code)"
    )


def test_gpr_st_09_two_worktrees_with_the_same_code_run_one_after_the_other(
    tmp_path: Path,
) -> None:
    """[GPR-ST-09] [Tier C - Integration] two worktrees with the same code run one after the other"""
    for forced in (False, True):
        case = tmp_path / ("forced" if forced else "plain")
        case.mkdir()
        counter, flag, command = gpr_support.waiting_check(case, red_from=2)
        repo = vint_support.make_repo(
            case, gpr_support.quality_files({"test": command})
        )
        linked = case / "linked"
        vint_support.git(
            repo, "worktree", "add", "-q", "-b", "epic/next", str(linked), "main"
        )
        args = ("run", "--base", "main")
        first = gpr_support.start(case, repo, gpr_support.BASE_GATE, *args)
        second = None
        try:
            gpr_support.until(counter.exists)
            second = gpr_support.start(
                case,
                linked,
                gpr_support.BASE_GATE,
                *args,
                *(("--force",) if forced else ()),
            )
            waiting = _first_line(second)
            flag_existed = flag.exists()
            flag.write_text("go", encoding="utf-8")
            first_out, _ = first.communicate(timeout=120)
            second_out, _ = second.communicate(timeout=120)
        finally:
            for proc in (first, second):
                if proc is not None and proc.poll() is None:
                    proc.kill()
                    proc.communicate()

        assert waiting == WAITING
        assert not flag_existed
        assert first.returncode == 0, first_out
        assert first_out.splitlines()[0] == PASS_LINE
        if forced:
            assert second.returncode == 1, second_out
            assert second_out.splitlines()[0] == RED_TEST_LINE
            assert len(_lines(counter)) == 2
            files = gpr_support.stored(repo)
            assert len(files) == 1
            assert _read(files[0])["verdict"] == "RED"
        else:
            assert second.returncode == 0, second_out
            assert second_out.splitlines()[0] == PASS_LINE
            assert len(_lines(counter)) == 1


def test_gpr_ar_01_a_base_run_lists_every_red_check_and_leaves_the_receipt_and_the_checkout_alone(
    tmp_path: Path,
) -> None:
    """[GPR-AR-01] [Tier C - Integration] a base run lists every red check and leaves the receipt and the checkout alone"""
    lint = gpr_support.check("print('lint boom'); raise SystemExit(1)")
    test = gpr_support.check(
        "for n in range(30): print('row', n)\nprint('test boom'); raise SystemExit(1)"
    )
    repo = vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"lint": lint, "test": test})
    )
    receipt = repo / gpr_support.RECEIPT
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(b'{"status": "PASS"}')

    proc = _gate(tmp_path, repo, "run")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert proc.stdout.splitlines()[0] == "BASE_GATE: RED python:lint, python:test"
    assert receipt.read_bytes() == b'{"status": "PASS"}'
    assert vint_support.git(repo, "status", "--porcelain") == ""
    files = gpr_support.stored(repo)
    assert len(files) == 1
    red = {entry["check"]: entry["output"] for entry in _read(files[0])["red"]}
    assert set(red) == {"python:lint", "python:test"}
    assert all(len(output) <= 10 for output in red.values())
    assert "lint boom" in red["python:lint"]
    assert "test boom" in red["python:test"]


def test_gpr_fr_01_a_base_run_that_cannot_judge_the_base_stores_nothing(
    tmp_path: Path,
) -> None:
    """[GPR-FR-01] [Tier C - Integration] a base run that cannot judge the base stores nothing"""
    uncommitted = (
        "BASE_GATE: UNKNOWN (nothing was run: uncommitted changes in src/app.py)"
    )
    cases: list[dict[str, Any]] = []

    def case(name: str, expected: str, **options: Any) -> None:
        cases.append({"name": name, "expected": expected, **options})

    case(
        "busy",
        "BASE_GATE: UNKNOWN (not evaluated: host_busy",
        overrides={
            "D3NEXUS_HOST_LOAD_MAX": "0.000001",
            "D3NEXUS_HOST_LOAD_WAIT": "0",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": None,
        },
    )
    case(
        "moved",
        "BASE_GATE: UNKNOWN (nothing was run: HEAD holds code changes that main lacks)",
        branch=True,
    )
    case("dirty", uncommitted, dirty=True)
    case(
        "no_registry",
        "BASE_GATE: NOT_CONFIGURED (.agents/quality/check_quality.json not found)",
        registry=False,
    )
    case("forced", "BASE_GATE: PASS", dirty=True, state=True, args=("--force",))
    case(
        "self_change",
        "BASE_GATE: UNKNOWN (not evaluated: after the run, uncommitted changes in src/app.py)",
        changes_code=True,
    )

    for options in cases:
        name = options["name"]
        directory = tmp_path / name
        directory.mkdir()
        counter = directory / "counter.txt"
        extra = ""
        if options.get("changes_code"):
            target = directory / "repo" / "src" / "app.py"
            extra = f"pathlib.Path({str(target)!r}).write_text('VALUE = 9\\n')\n"
        files = (
            gpr_support.quality_files({"test": _counting(counter, extra)})
            if options.get("registry", True)
            else {"src/app.py": "VALUE = 1\n"}
        )
        repo = vint_support.make_repo(directory, files)
        overrides = dict(options.get("overrides", {}))
        if "overrides" in options:
            overrides["D3NEXUS_LOCK_DIR"] = str(directory / "locks")
        before = None
        if options.get("state"):
            before = gpr_support.put_state(repo).read_bytes()
        if options.get("branch"):
            vint_support.git(repo, "checkout", "-q", "-b", "epic/demo")
            vint_support.commit(
                repo, "[DEMO] Change code", {"src/app.py": "VALUE = 2\n"}
            )
        if options.get("dirty"):
            (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")

        proc = _gate(directory, repo, "run", *options.get("args", ()), **overrides)

        assert proc.returncode == 0, (name, proc.stdout + proc.stderr)
        assert proc.stdout.startswith(options["expected"]), (name, proc.stdout)
        assert bool(_lines(counter)) == bool(options.get("changes_code")), name
        if before is not None:
            assert gpr_support.stored(repo)[0].read_bytes() == before
            assert (
                "warning: nothing was run: uncommitted changes in src/app.py"
                in proc.stderr
            )
        else:
            assert gpr_support.stored(repo) == [], name


def test_gpr_fr_09_an_owner_line_counts_only_when_it_names_a_task_of_the_epic(
    tmp_path: Path,
) -> None:
    """[GPR-FR-09] [Tier C - Integration] an owner line counts only when it names a task of the epic"""
    repo = gpr_support.epic_repo(tmp_path)
    gpr_support.put_state(repo, red=("python:test",))
    hld = repo / gpr_support.EPIC_PATH / "demo.md"
    original = hld.read_text(encoding="utf-8")
    no_owner = "python:test is red on the base and has no owner"
    malformed = (
        "malformed line, expected 'Base gate owner: <provider>:<capability> -> task_NN': "
        "Base gate owner: python:test task_01"
    )
    versions = [
        (
            "Base gate owner: python:test -> task_01\n",
            0,
            "BASE_GATE: RED python:test (owner task_01)",
        ),
        (
            "Base gate owner: python:test -> task_09\n",
            1,
            "python:test: owner task_09 is not a task of this epic",
        ),
        ("", 1, no_owner),
        ("Base gate owner: python:test task_01\n", 1, malformed),
        ("```text\nBase gate owner: python:test -> task_01\n```\n", 1, no_owner),
    ]

    for text, code, expected in versions:
        hld.write_text(f"{original}\n{text}", encoding="utf-8")

        proc = _gate(tmp_path, repo, "show", "--epic-dir", "demo")

        assert proc.returncode == code, (text, proc.stdout + proc.stderr)
        assert expected in proc.stdout.splitlines(), (text, proc.stdout)

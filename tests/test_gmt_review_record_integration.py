"""Clear sections in a review record, and quota before a review (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-05: A section after the last round belongs to no round
- GMT-HP-06: The quota check for reviews tells in advance whether a reviewer can run
- GMT-EC-07: A heading inside a code fence does not end a round
- GMT-ST-03: A new revision archives the rounds and keeps the other sections
- GMT-AR-04: Every reader of a review record ends a round at the same place
- GMT-FR-04: The quota check for reviews refuses a mixed call and does not block without data
- GMT-FR-07: A decision for a round leaves every other section as it is

Every repository and home is a folder under `tmp_path`. No reviewer can start: the launcher of the runner
fails the test, and the quota data comes from a hook of the runner.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import rvi_support as rs

EPIC = rs.EPIC
ROUND_SHA = "2" * 40
HEADER = ("| # | Severity | Location | Problem | Decision |", "|---|---|---|---|---|")
SECTION_HEADING = "## Post-Merge Review 2026-12-20"
SCRIPT_FOLDERS = (
    rs.KIT / "scripts",
    rs.DEV_SCRIPTS,
    rs.KIT / "skills" / "check-tasks" / "resources" / "scripts",
    rs.KIT / "skills" / "dev-lifecycle" / "resources" / "scripts",
)


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = rs.environment(tmp_path)
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, env[name])
    for name in list(os.environ):
        if name.startswith("GIT_") or name in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
            monkeypatch.delenv(name)
    for folder in SCRIPT_FOLDERS:
        monkeypatch.syspath_prepend(str(folder))


def _module(name: str) -> ModuleType:
    return importlib.import_module(name)


def _row(number: int, severity: str, decision: str = "") -> str:
    return f"| {number} | {severity} | `src/app.py:{number}` | Problem {number} | {decision} |"


def _round(number: int, *rows: str, fenced: Sequence[str] = ()) -> list[str]:
    """A completed round; the lines of `fenced` stand between two fields of its header."""
    return [
        f"## Round {number}",
        "",
        f"- **SHA**: {ROUND_SHA}",
        "- **Status**: completed",
        *fenced,
        "- **Verdict**: PASS",
        "",
        *HEADER,
        *rows,
        "",
    ]


def _record(
    section: Sequence[str],
    *,
    second: str = "dismissed: not a defect",
    fenced: Sequence[str] = (),
) -> str:
    """Two rounds in which every finding has a decision, and `section` behind them."""
    return "\n".join(
        [
            "# Cross-Model Review: demo",
            "",
            *_round(1, _row(1, "Important", "fixed in 1111111")),
            *_round(2, _row(2, "Important", second), fenced=fenced),
            *section,
        ]
    )


def _section(heading: str = SECTION_HEADING, *lines: str) -> list[str]:
    return [heading, "", *lines, *HEADER, _row(9, "Critical"), ""]


def _write_record(repo: Path, name: str, text: str) -> Path:
    path = repo / ".devtool" / "epic" / EPIC / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _runner_command(
    repo: Path, tmp_path: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(rs.REVIEW_SCRIPT), *args],
        cwd=repo,
        env=rs.environment(tmp_path),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _lifecycle(repo: Path, tmp_path: Path) -> Any:
    module = _module("lifecycle_runner")
    config = module.RunnerConfig(real_home=tmp_path / "home")
    return module.LifecycleRunner(root=repo, epic_slug=EPIC, config=config)


def test_gmt_hp_05_a_section_after_the_last_round_belongs_to_no_round(
    tmp_path: Path,
) -> None:
    """[GMT-HP-05] [Tier C - Integration] a section after the last round belongs to no round."""
    rer: Any = _module("run_external_review")
    repo = rs.repository(tmp_path)
    second = _round(2, _row(2, "Important", "dismissed: not a defect"))
    text = _record(_section())
    _write_record(repo, "review_results.md", text)

    rounds = rer.rounds_in(text)

    assert [number for number, _ in rounds] == [1, 2]
    assert rounds[1][1] == second[1:]
    done = _runner_command(repo, tmp_path, "check", "--epic-dir", EPIC)
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


def _priority(tmp_path: Path, *providers: str) -> None:
    target = tmp_path / "home" / ".d3nexus" / "personas.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    layer = {"schema_version": 1, "review": {"provider_priority": list(providers)}}
    target.write_text(json.dumps(layer), encoding="utf-8")


def _hooks(
    dev_config: Any,
    monkeypatch: pytest.MonkeyPatch,
    quota: dict[str, Any],
    pool: Sequence[str] = (),
) -> None:
    """Put stand-ins into the runner module that `dev_config.py` loads; a started reviewer fails the test."""
    stub_pool: Any = _module("dtrp_support").StubPool
    rer = dev_config._load_external_review_module()

    def fetch(cli: str, profile: str | None = None) -> dict[str, Any]:
        data = quota.get(cli, {})
        if isinstance(data, Exception):
            raise data
        return dict(data)

    def launch(*_args: Any, **_kwargs: Any) -> None:
        pytest.fail("a reviewer program was started")

    hooks = {
        "_quota_fetcher_override": fetch,
        "_pool_override": stub_pool(rer._load_pool_module(), pool),
        "_binary_resolver_override": lambda cli: f"/stub/bin/{cli}",
        "_resident_probe_override": lambda _profile: False,
        "_launcher_override": launch,
    }
    for name, hook in hooks.items():
        monkeypatch.setattr(rer, name, hook)


def _quota_check(
    dev_config: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str], *args: str
) -> tuple[int, str, str]:
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    code = dev_config.main(["--project-root", str(project), "quota-check", *args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_gmt_hp_06_the_quota_check_for_reviews_tells_in_advance_whether_a_reviewer_can_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[GMT-HP-06] [Tier C - Integration] the quota check for reviews tells in advance whether a reviewer can run."""
    dev_config: Any = _module("dev_config")
    full = {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 1.0},
        "geminiWeekly": {"fraction": 1.0},
    }
    empty_5h = {"fraction": 0.0, "resetTimeLocal": "15:00", "countdown": "2h 10m"}
    quota: dict[str, dict[str, Any]] = {
        "claude": {**full, "gemini5h": empty_5h},
        "codex": full,
    }
    _priority(tmp_path, "claude", "codex")
    _hooks(dev_config, monkeypatch, quota)

    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")

    assert code == 0, err
    claude, codex = out.splitlines()
    assert claude.startswith("claude: INSUFFICIENT [quota: ")
    assert "5H resets=15:00 (2h 10m)" in claude
    assert codex == "codex: OK"

    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review", "--json")

    assert code == 0, err
    report = json.loads(out)
    detail = report["providers"][0].pop("detail")
    assert "5H resets=15:00 (2h 10m)" in detail
    assert report == {
        "sufficient": True,
        "providers": [
            {"provider": "claude", "sufficient": False},
            {"provider": "codex", "sufficient": True, "detail": ""},
        ],
    }

    empty_week = {"fraction": 0.0, "resetTimeLocal": "2026-12-27 06:00"}
    quota["codex"] = {**full, "geminiWeekly": empty_week}
    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")

    assert code == 2, err
    claude, codex = out.splitlines()
    assert claude.startswith("claude: INSUFFICIENT")
    assert codex.startswith("codex: INSUFFICIENT [quota: ")
    assert "7D resets=2026-12-27 06:00" in codex

    # Two empty profiles of a pool give their reason once, with its reset and without their names.
    # `sharedPool` makes the Argon pool of the default agy model judge the 5-hour window.
    argon = {"fraction": 0.9, "sharedPool": True}
    spent = {"status": "ACTIVE", "gemini5h": empty_5h, "argonWeekly": argon}
    _priority(tmp_path, "agy")
    _hooks(dev_config, monkeypatch, {"agy": spent}, pool=("pool-alpha", "pool-beta"))
    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")

    assert code == 2, err
    assert out.startswith("agy: INSUFFICIENT [quota: ")
    assert out.count("5H resets=15:00 (2h 10m)") == 1
    assert "pool-" not in out + err

    # The text of a failed check can name a profile or its folder, so it is left out.
    denied = OSError("cannot read antigravity_homes/pool-alpha/state")
    _hooks(dev_config, monkeypatch, {"agy": denied}, pool=("pool-alpha", "pool-beta"))
    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")

    assert (code, out) == (2, "agy: INSUFFICIENT [quota check error]\n"), err

    _priority(tmp_path, "claude")
    _hooks(dev_config, monkeypatch, {"claude": denied})
    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")

    assert (code, out) == (2, "claude: INSUFFICIENT [quota check error]\n"), err


def test_gmt_ec_07_a_heading_inside_a_code_fence_does_not_end_a_round() -> None:
    """[GMT-EC-07] [Tier C - Integration] a heading inside a code fence does not end a round."""
    rer: Any = _module("run_external_review")
    for mark in ("`", "~"):
        outer, inner = mark * 4, mark * 3
        body = ["", "Raw output:", "", outer, "## Summary", inner, "## Notes", outer]
        body.append("A line of the round.")

        rounds = rer.rounds_in("\n".join(["## Round 1", *body]))

        assert rounds == [(1, body)], mark


def test_gmt_st_03_a_new_revision_archives_the_rounds_and_keeps_the_other_sections(
    tmp_path: Path,
) -> None:
    """[GMT-ST-03] [Tier C - Integration] a new revision archives the rounds and keeps the other sections."""
    rer: Any = _module("run_external_review")
    preamble = "# Cross-Model Review: demo\n\nA note for every round.\n\n"
    earlier = (
        "## Superseded Rounds\n\n### Revision 1 — Round 1\n\n"
        "- **Archived-At**: 2026-12-01T00:00:00Z (superseded by --new-revision)\n"
        "- **Verdict**: PASS\n\n"
    )
    first = "\n".join(_round(1, _row(1, "Important", "fixed in 1111111"))) + "\n"
    merge = (
        f"{SECTION_HEADING}\n\nThis line ends with two blanks.  \n\n"
        + "\n".join([*HEADER, _row(9, "Critical")])
        + "\n\n"
    )
    second = "\n".join(_round(2, _row(2, "Minor", "fixed in 2222222"))) + "\n"
    notes = "## Notes\n\n```\n## Round 7\n```\n\nThe last line.\n"
    path = _write_record(
        tmp_path,
        "review_results.md",
        preamble + earlier + first + merge + second + notes,
    )

    assert rer.archive_superseded_rounds(path) == 2

    text = path.read_text(encoding="utf-8")
    assert text.startswith(preamble + earlier)
    assert [line for line in text.splitlines() if line.startswith("### ")] == [
        "### Revision 1 — Round 1",
        "### Revision 2 — Round 1",
        "### Revision 2 — Round 2",
    ]
    archive = text[: text.index(SECTION_HEADING)]
    assert _row(1, "Important", "fixed in 1111111") in archive
    assert _row(2, "Minor", "fixed in 2222222") in archive
    assert text.endswith(merge + notes)

    new_round = "\n".join(_round(1, _row(3, "Minor"))) + "\n"
    path.write_text(text + "\n" + new_round, encoding="utf-8")
    assert rer.rounds_in(path.read_text(encoding="utf-8")) == [
        (1, new_round.splitlines()[1:])
    ]


def _what_each_reader_returns(
    path: Path, text: str, lifecycle: Any
) -> dict[str, object]:
    """Round 2 of the record `text` as each reader of a review record returns it."""
    rer: Any = _module("run_external_review")
    critic: Any = _module("critic_review")
    tasks: Any = _module("check_tasks")

    def facts(lines: list[str]) -> tuple[list[str], list[str], bool]:
        return (
            [line for line in lines if line.startswith("| ") and "src/" in line],
            [line for line in lines if line.startswith("- **Verdict**")],
            any("abc1234" in line for line in lines),
        )

    entry = critic._parse_review_rounds(text)[1]
    summary = tasks._parse_review_rounds_summary(path, ROUND_SHA, None, None, "code")
    return {
        "runner": facts(dict(rer.rounds_in(text))[2]),
        "critic": (entry.number, entry.meta.get("verdict"), entry.blocking_findings),
        "dashboard sections": facts(dict(tasks._scan_round_headings(text))[2]),
        "dashboard summary": (
            summary["round"],
            summary["verdict"],
            summary["has_fix_commit"],
        ),
        "lifecycle arbiter": lifecycle._has_pending_arbiter_extra_round("code", 2),
        "lifecycle metadata": lifecycle._read_round_metadata("code", 2),
        "lifecycle findings": [
            [
                (row["id"], row["severity"])
                for row in lifecycle._parse_finding_rows(
                    text, "Cross-Model", target_round=2, armed_triage=armed
                )
            ]
            for armed in (False, True)
        ],
    }


def _page_reads_a_round_outside_its_code_fences(repo: Path) -> None:
    """A raw output may quote a record: the dashboard page takes no field, round or table from it."""
    server: Any = _module("tasks_server")
    quoted = (
        "Raw output:",
        "",
        "```text",
        "- **Kind**: principal",
        "- **Verdict**: FAIL",
        "```",
        "",
    )

    _write_record(repo, "review_results.md", _record(quoted))
    page = server.parse_review_results(repo, EPIC, 2)
    assert (page["kind"], page["verdict"]) == ("cross-model", "PASS")
    assert page["raw_output"] == "- **Kind**: principal\n- **Verdict**: FAIL"
    assert [finding["id"] for finding in page["findings"]] == ["2"]

    # The raw output is complete also when it quotes code blocks and stands in a longer fence.
    inner = "a finding\n```text\nquoted\n```\nthe end"
    for mark in ("````", "~~~"):
        block = ("Raw output:", "", f"{mark}text", *inner.split("\n"), mark, "")
        _write_record(repo, "review_results.md", _record(block))
        page = server.parse_review_results(repo, EPIC, 2)
        assert page["raw_output"] == inner, mark

    # Without any round heading the whole text is the round.
    whole = ["- **Verdict**: PASS", "", *HEADER, _row(1, "Important"), "", *quoted]
    _write_record(repo, "review_results.md", "\n".join(whole))
    page = server.parse_review_results(repo, EPIC)
    assert (page["kind"], page["verdict"]) == ("cross-model", "PASS")

    # A code block ahead of the table does not hide the findings.
    _write_record(
        repo, "review_results.md", _record((), fenced=("```", "a command", "```"))
    )
    page = server.parse_review_results(repo, EPIC, 2)
    assert [finding["id"] for finding in page["findings"]] == ["2"]

    # A quoted verdict does not complete a running round.
    running = ["## Round 2", "", "- **Status**: running", "", *quoted]
    rounds = [*_round(1, _row(1, "Important", "fixed in 1111111")), *running]
    _write_record(repo, "review_results.md", "\n".join(rounds))
    page = server.parse_review_results(repo, EPIC)
    assert (page["round"], page["verdict"]) == (1, "PASS")


def test_gmt_ar_04_every_reader_of_a_review_record_ends_a_round_at_the_same_place(
    tmp_path: Path,
) -> None:
    """[GMT-AR-04] [Tier C - Integration] every reader of a review record ends a round at the same place."""
    full_auto: Any = _module("full_auto_mode")
    repo = rs.repository(tmp_path)
    full_auto.arm_full_auto(repo, epics=[EPIC], base_branch="main")
    assert full_auto.consume_arbiter_extra_round(repo, EPIC) is True
    lifecycle = _lifecycle(repo, tmp_path)
    lifecycle.state.cross_model_round = 2

    extra = (
        "- **Verdict**: FAIL",
        "",
        "The older findings were fixed in abc1234.",
        "",
    )
    plain = _section(SECTION_HEADING, *extra)
    forms = {
        "as it is": _record(plain),
        "a tab behind the marks": _record(
            _section("##\tPost-Merge Review 2026-12-20", *extra)
        ),
        "two blanks in front": _record(_section(f"  {SECTION_HEADING}", *extra)),
        "a fence of tildes": _record(plain, fenced=("~~~", "## Notes", "```", "~~~")),
        "a longer closing fence": _record(plain, fenced=("```", "## Notes", "`````")),
    }
    expected = (
        [_row(2, "Important", "dismissed: not a defect")],
        ["- **Verdict**: PASS"],
        False,
    )
    round_two = {
        "runner": expected,
        "critic": (2, "PASS", 1),
        "dashboard sections": expected,
        "dashboard summary": (2, "PASS", False),
        "lifecycle arbiter": False,
        "lifecycle metadata": {
            "sha": ROUND_SHA,
            "status": "completed",
            "verdict": "PASS",
        },
        "lifecycle findings": [[("2", "Important")], [("2", "Important")]],
    }

    for form, text in forms.items():
        path = _write_record(repo, "review_results.md", text)
        assert _what_each_reader_returns(path, text, lifecycle) == round_two, form

    # The section also ends the fields of a round that has no findings table yet.
    bare_round = ["## Round 2", "", "- **Status**: completed", "- **Verdict**: PASS"]
    for heading in (SECTION_HEADING, "##\tPost-Merge Review 2026-12-20"):
        text = "\n".join([*bare_round, "", *_section(heading, *extra)])
        _write_record(repo, "review_results.md", text)
        assert lifecycle._read_round_metadata("code", 2)["verdict"] == "PASS", heading

    # The arbiter does see a fix that the round itself holds.
    _write_record(repo, "review_results.md", _record(plain, second="fixed in 3333333"))
    assert lifecycle._has_pending_arbiter_extra_round("code", 2) is True

    _page_reads_a_round_outside_its_code_fences(repo)


def test_gmt_fr_04_the_quota_check_for_reviews_refuses_a_mixed_call_and_does_not_block_without_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[GMT-FR-04] [Tier C - Integration] the quota check for reviews refuses a mixed call and does not block without data."""
    dev_config: Any = _module("dev_config")
    _priority(tmp_path, "claude", "codex")
    _hooks(dev_config, monkeypatch, {})

    mixed = _quota_check(
        dev_config, tmp_path, capsys, "--review", "--personas", "programmer"
    )

    assert mixed == (1, "", "Error: --review cannot be combined with --personas\n")
    code, out, err = _quota_check(dev_config, tmp_path, capsys, "--review")
    assert (code, out) == (0, "claude: OK\ncodex: OK\n"), err


def test_gmt_fr_07_a_decision_for_a_round_leaves_every_other_section_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-FR-07] [Tier C - Integration] a decision for a round leaves every other section as it is."""
    repo = rs.repository(tmp_path)
    section = [
        SECTION_HEADING,
        "",
        "- **SHA**: abc1234",
        "",
        *HEADER,
        _row(1, "Critical"),
        _row(2, "Important"),
        "",
    ]
    record = "\n".join(
        [
            "# Review: demo",
            "",
            *_round(1, _row(1, "Minor"), _row(2, "Minor")),
            *section,
        ]
    )
    behind = record[record.index(SECTION_HEADING) :]
    lifecycle = _lifecycle(repo, tmp_path)
    monkeypatch.setattr(
        lifecycle, "_dispatch_persona", lambda *_a, **_kw: (0, "ok", "", True)
    )

    def command(sha: str) -> bool:
        done = _runner_command(
            repo,
            tmp_path,
            "record-decision",
            "--epic-dir",
            EPIC,
            "--round",
            "1",
            "--finding",
            "all",
            "--decision",
            f"fixed in {sha}",
        )
        assert done.returncode == 0, done.stderr
        return True

    writers = (
        ("review_results.md", command),
        ("principal_review.md", lambda _sha: lifecycle._apply_minor_fixes(1)),
        ("principal_review.md", lambda _sha: lifecycle._apply_aligned_fixes(1)),
        ("review_results.md", lambda _sha: lifecycle._record_review_decisions(1)),
    )
    for index, (name, write) in enumerate(writers):
        path = _write_record(repo, name, record)
        rs.git(repo, "add", "-A")
        rs.git(repo, "commit", "-q", "--allow-empty", "-m", f"record {index}")
        sha = rs.git(repo, "rev-parse", "HEAD")[:7]

        assert write(sha) is True, index

        text = path.read_text(encoding="utf-8")
        assert text[text.index(SECTION_HEADING) :] == behind, index
        first_round = text[: text.index(SECTION_HEADING)]
        for number in (1, 2):
            assert _row(number, "Minor", f"fixed in {sha}") in first_round, index

    # The two writers of a header line stay in a round that has no table to end its header.
    rer: Any = _module("run_external_review")
    for upsert, args in (
        (rer._upsert_round_meta_line, (1, "SHA", "3" * 40)),
        (lifecycle._upsert_post_sweep_sha, (1, "3" * 40)),
    ):
        behind_lines = [
            "##\tPost-Merge Review",
            "",
            "- **SHA**: abc1234",
            "- **Post-Sweep-SHA**: abc1234",
        ]
        lines = ["## Round 1", "", "- **Status**: completed", "", *behind_lines]

        written = upsert(lines, *args)

        assert written[-len(behind_lines) :] == behind_lines
        assert len(written) == len(lines) + 1

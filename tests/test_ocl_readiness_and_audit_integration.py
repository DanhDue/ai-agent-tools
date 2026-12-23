"""Integration tests for the Observations Addressed table at readiness, in the audit and at Gate 5.

Covers: OCL-HP-04, OCL-EC-04, OCL-ST-04, OCL-AR-04, OCL-FR-04.

Every repository and every observation log lives in `tmp_path`. Readiness and the audit run as
subprocesses, so the printed lines are the ones Role 1.0 reads; the final report is rendered by the
lifecycle runner on a repository whose `epic_audit.json` is bound to HEAD.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

import dtrp_support as ds
import vint_support as support

LIFECYCLE_SCRIPTS = (
    support.KIT_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
)
for _directory in (str(LIFECYCLE_SCRIPTS), str(support.DI_SCRIPTS)):
    if _directory not in sys.path:
        sys.path.insert(0, _directory)

import lifecycle_runner

registry_mod = support.load_script_module("verify_polyglot_registry")
FIXTURE_HLD_TEXT = support.hld_text

HEADER = "| Observation | Outcome | Still open |\n| :--- | :--- | :--- |"
PARTIAL_TEXT = "Only Python is covered."
TWO_ROWS = (("2600", "resolved", ""), ("2601", "partial", PARTIAL_TEXT))
PREFIX = "R7 WARN observations addressed: "
MISSING_LINE = f"{PREFIX}the HLD has no `## Observations Addressed` section"
ARCHIVED_LINE = f"{PREFIX}#2600 is already archived"
NO_LOG_LINE = (
    "R7 NOTE observations addressed: observation log not found; ids not checked"
)
NONE_SECTION = "## Observations Addressed\n\nNone.\n\n"
TOC_ENTRY = "- [Observations Addressed](#observations-addressed)\n"
AUDIT_PREFIX = "OBSERVATIONS_ADDRESSED: "
UNKNOWN_LINE = f"{AUDIT_PREFIX}unknown (no current audit receipt)"
SUMMARY_HEADING = "## Review Lifecycle Summary"
GREEN = ("V1", "GREEN", "true", "exit 0", "")


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No ambient pinned log, no real home, and a log folder that does not exist yet."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    monkeypatch.delenv("D3NEXUS_OBS_LOG", raising=False)
    monkeypatch.setenv("D3NEXUS_OBS_DIR", str(tmp_path / "obs"))


def table(*rows: Sequence[str]) -> str:
    """The section body: the header, one separator and one line per row."""
    return "\n".join([HEADER, *("| " + " | ".join(cells) + " |" for cells in rows)])


def hld(body: str | None, **options: Any) -> str:
    """The fixture feature HLD whose Observations Addressed section holds `body`, or none."""
    text = ds.feature_hld(**options)
    assert NONE_SECTION in text and TOC_ENTRY in text
    section = "" if body is None else f"## Observations Addressed\n\n{body}\n\n"
    text = text.replace(NONE_SECTION, section)
    return text if body is not None else text.replace(TOC_ENTRY, "")


def write_log(
    tmp_path: Path, *, active: Sequence[int] = (), archived: Sequence[int] = ()
) -> None:
    """The observation log of `D3NEXUS_OBS_DIR`: one open entry per `active` id, one archived per `archived`."""
    log = tmp_path / "obs" / "observation-log"
    (log / "archive").mkdir(parents=True)
    for folder, ids in ((log, active), (log / "archive", archived)):
        for obs_id in ids:
            (folder / f"{obs_id:04d}-entry.md").write_text(
                f"---\nid: {obs_id}\ntitle: Entry {obs_id}\nstatus: open\n---\n\nBody.\n",
                encoding="utf-8",
            )


def design_repo(tmp_path: Path, name: str, text: str, **options: Any) -> Path:
    """A fixture design repository `<tmp_path>/<name>/repo` with `text` as its HLD."""
    (tmp_path / name).mkdir()
    return ds.make_design_repo(tmp_path / name, hld=text, **options)


def lines_of(done: subprocess.CompletedProcess[str]) -> list[str]:
    return done.stdout.splitlines()


def mentions(done: subprocess.CompletedProcess[str]) -> list[str]:
    """The printed lines that contain the words `observations addressed`, whatever their case."""
    return [line for line in lines_of(done) if "observations addressed" in line.lower()]


def completed_epic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    body: str | None,
) -> support.FixtureEpic:
    """A repository with one done task whose HLD holds the section `body`, or no section."""
    (tmp_path / name).mkdir()

    def with_section(epic_dir: str) -> str:
        section = "" if body is None else f"\n## Observations Addressed\n\n{body}\n"
        return FIXTURE_HLD_TEXT(epic_dir) + section

    monkeypatch.setattr(support, "hld_text", with_section)
    task = support.FixtureTask(
        stem="task_01_demo",
        allowed=("src/demo.py",),
        rows=(GREEN,),
        files={"src/demo.py": "VALUE = 1\n"},
        red_na="the change is covered by the audit",
    )
    return support.make_fixture_epic(
        tmp_path / name, base_files={"README.md": "# Demo\n"}, tasks=[task]
    )


def audit(epic: support.FixtureEpic) -> subprocess.CompletedProcess[str]:
    return support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
    )


def audit_receipt(epic: support.FixtureEpic) -> dict[str, Any]:
    path = epic.worktree / "build" / "quality" / "epic_audit.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def printed_line(done: subprocess.CompletedProcess[str]) -> str:
    """The `OBSERVATIONS_ADDRESSED:` line of an audit, asserted to sit directly before `Result:`."""
    lines = lines_of(done)
    result = next(i for i, line in enumerate(lines) if line.startswith("Result:"))
    assert lines[result - 1].startswith(AUDIT_PREFIX), done.stdout
    assert sum(line.startswith(AUDIT_PREFIX) for line in lines) == 1, done.stdout
    return lines[result - 1]


def make_runner(root: Path) -> Any:
    config = lifecycle_runner.RunnerConfig(base_branch="main")
    return lifecycle_runner.LifecycleRunner(root=root, epic_slug="demo", config=config)


def report_repo(tmp_path: Path, name: str) -> Path:
    (tmp_path / name).mkdir()
    return support.make_repo(
        tmp_path / name, {"src/calc.py": "def add(a, b):\n    return a + b\n"}
    )


def write_audit_receipt(
    repo: Path, fields: Mapping[str, Any], *, tree: str | None = None
) -> None:
    """Write `build/quality/epic_audit.json` bound to `tree`, default the code tree at HEAD."""
    path = repo / "build" / "quality" / "epic_audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    bound = tree or registry_mod.compute_code_tree_fingerprint(repo)
    path.write_text(
        json.dumps(
            {"result": "PASS", "human_read": False, "reasons": [], **fields}
            | {"code_tree_sha": bound}
        ),
        encoding="utf-8",
    )


def test_ocl_hp_04_readiness_accepts_table_and_audit_prints_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[OCL-HP-04] [Tier C - Integration] Readiness accepts a valid table and the audit prints the declared outcomes before the Result line."""
    write_log(tmp_path, active=(2600, 2601))
    repo = design_repo(tmp_path, "design", hld(table(*TWO_ROWS)))
    epic = completed_epic(tmp_path, monkeypatch, "audited", table(*TWO_ROWS))

    ready = ds.readiness(repo)
    done = audit(epic)

    assert ready.returncode == 0, ready.stdout
    assert mentions(ready) == []
    assert done.returncode == 0, done.stdout
    assert printed_line(done) == "OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601"
    last_two = lines_of(done)[-2:]
    assert last_two[0].startswith("HUMAN_READ_REQUIRED:")
    assert last_two[1].startswith("EPIC_AUDIT:")
    assert audit_receipt(epic)["observations_addressed"] == {
        "state": "declared",
        "resolved": [2600],
        "partial": [2601],
    }


def test_ocl_ec_04_a_missing_table_warns_on_a_current_hld_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[OCL-EC-04] [Tier C - Integration] A missing table is a warning on a current HLD, nothing on a legacy HLD, and None is clean."""
    write_log(tmp_path)
    current = design_repo(tmp_path, "current", hld(None))
    legacy = design_repo(
        tmp_path,
        "legacy",
        hld(None, kind=None, status="Packaged"),
        packaged=True,
    )
    declared = design_repo(tmp_path, "declared", hld("None."))
    missing_epic = completed_epic(tmp_path, monkeypatch, "audit-current", None)
    none_epic = completed_epic(tmp_path, monkeypatch, "audit-declared", "None.")

    current_done = ds.readiness(current)
    legacy_done = ds.readiness(legacy)
    declared_done = ds.readiness(declared)

    assert current_done.returncode == 0, current_done.stdout
    assert MISSING_LINE in lines_of(current_done)
    assert legacy_done.returncode == 0, legacy_done.stdout
    assert mentions(legacy_done) == []
    assert declared_done.returncode == 0, declared_done.stdout
    assert mentions(declared_done) == []
    assert printed_line(audit(missing_epic)) == f"{AUDIT_PREFIX}section missing"
    assert printed_line(audit(none_epic)) == f"{AUDIT_PREFIX}none declared"
    assert audit_receipt(missing_epic)["observations_addressed"] == {
        "state": "missing",
        "resolved": [],
        "partial": [],
    }
    assert audit_receipt(none_epic)["observations_addressed"] == {
        "state": "none",
        "resolved": [],
        "partial": [],
    }


def test_ocl_st_04_an_archived_id_warns_until_the_hld_is_done(
    tmp_path: Path,
) -> None:
    """[OCL-ST-04] [Tier C - Integration] An archived id is a warning before the epic is Done and silent after."""
    write_log(tmp_path, archived=(2600,))
    body = table(("2600", "resolved", ""))
    repo = design_repo(tmp_path, "design", hld(body, status="Draft (Stage 2)"))

    draft = ds.readiness(repo)
    (repo / ds.EPIC_PATH / f"{ds.EPIC}.md").write_text(
        hld(body, status="Done"), encoding="utf-8"
    )
    done = ds.readiness(repo)

    assert draft.returncode == 0, draft.stdout
    assert ARCHIVED_LINE in lines_of(draft)
    assert done.returncode == 0, done.stdout
    assert mentions(done) == []


def test_ocl_st_04_the_final_report_shows_the_line_of_a_current_receipt(
    tmp_path: Path,
) -> None:
    """[OCL-ST-04] [Tier C - Integration] The final report shows the audit line rebuilt from a current receipt."""
    repo = report_repo(tmp_path, "report")
    declared = {"state": "declared", "resolved": [2600], "partial": []}
    write_audit_receipt(repo, {"observations_addressed": declared})

    report = make_runner(repo).render_final_executive_report()

    lines = report.splitlines()
    line = f"{AUDIT_PREFIX}resolved=2600 partial=none"
    assert line in lines
    at = lines.index(line)
    assert lines[at + 1 : at + 3] == ["", SUMMARY_HEADING]
    assert lines[0] == "# Executive Review Report: Epic 'demo'"
    assert lines[1] == ""
    assert lines[2].startswith("HUMAN_READ_REQUIRED:")


@pytest.mark.parametrize(
    ("value", "line"),
    [
        (
            {"state": "declared", "resolved": [2600, 2601], "partial": [2602, 2603]},
            "OBSERVATIONS_ADDRESSED: resolved=2600,2601 partial=2602,2603",
        ),
        (
            {"state": "none", "resolved": [], "partial": []},
            "OBSERVATIONS_ADDRESSED: none declared",
        ),
        (
            {"state": "missing", "resolved": [], "partial": []},
            "OBSERVATIONS_ADDRESSED: section missing",
        ),
        (
            {"state": "malformed", "resolved": [], "partial": []},
            "OBSERVATIONS_ADDRESSED: malformed",
        ),
    ],
    ids=["declared", "none", "missing", "malformed"],
)
def test_ocl_st_04_the_final_report_repeats_each_audit_form(
    tmp_path: Path, value: Mapping[str, Any], line: str
) -> None:
    """[OCL-ST-04] [Tier C - Integration] The final report repeats each of the four forms the audit prints."""
    repo = report_repo(tmp_path, "report")
    write_audit_receipt(repo, {"observations_addressed": value})

    assert line in make_runner(repo).render_final_executive_report().splitlines()


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"observations_addressed": "declared"},
        {"observations_addressed": {"state": "later", "resolved": [], "partial": []}},
        {
            "observations_addressed": {
                "state": "declared",
                "resolved": ["2600"],
                "partial": [],
            }
        },
        {
            "observations_addressed": {
                "state": "declared",
                "resolved": [True],
                "partial": [],
            }
        },
        {"observations_addressed": {"state": "declared", "resolved": [2600]}},
    ],
    ids=[
        "absent",
        "not-a-mapping",
        "unknown-state",
        "string-id",
        "bool-id",
        "no-partial",
    ],
)
def test_ocl_st_04_the_final_report_says_unknown_for_a_value_it_cannot_trust(
    tmp_path: Path, fields: Mapping[str, Any]
) -> None:
    """[OCL-ST-04] [Tier C - Integration] A receipt without a usable value gives the unknown form."""
    repo = report_repo(tmp_path, "report")
    write_audit_receipt(repo, fields)

    report = make_runner(repo).render_final_executive_report()

    assert UNKNOWN_LINE in report.splitlines()
    assert report.count(AUDIT_PREFIX) == 1


def test_ocl_st_04_the_final_report_says_unknown_without_a_current_receipt(
    tmp_path: Path,
) -> None:
    """[OCL-ST-04] [Tier C - Integration] A missing or stale receipt gives the unknown form."""
    repo = report_repo(tmp_path, "report")
    absent = make_runner(repo).render_final_executive_report()
    declared = {"state": "declared", "resolved": [2600], "partial": []}
    write_audit_receipt(repo, {"observations_addressed": declared}, tree="0" * 40)
    stale = make_runner(repo).render_final_executive_report()

    assert UNKNOWN_LINE in absent.splitlines()
    assert UNKNOWN_LINE in stale.splitlines()
    assert "resolved=2600" not in stale


def test_ocl_ar_04_an_unresolved_log_is_one_note_and_the_audit_never_needs_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[OCL-AR-04] [Tier C - Integration] Readiness degrades to one note when the log cannot be resolved and the audit never needs the log."""
    monkeypatch.setenv("D3NEXUS_OBS_DIR", str(tmp_path / "no-such-folder"))
    body = table(("2600", "resolved", ""))
    repo = design_repo(tmp_path, "design", hld(body))
    epic = completed_epic(tmp_path, monkeypatch, "audited", body)

    ready = ds.readiness(repo)
    done = audit(epic)

    assert ready.returncode == 0, ready.stdout
    assert lines_of(ready).count(NO_LOG_LINE) == 1
    assert "R7 FAIL" not in ready.stdout
    assert lines_of(ready)[-1].startswith("Result: 0 FAIL")
    assert mentions(ready) == [NO_LOG_LINE]
    assert done.returncode == 0, done.stdout
    assert printed_line(done) == "OBSERVATIONS_ADDRESSED: resolved=2600 partial=none"


FAILING_ROWS = {
    "not-a-number": (("abc", "resolved", ""),),
    "listed-twice": (("2600", "resolved", ""), ("2600", "resolved", "")),
    "unknown-outcome": (("2600", "fixed", ""),),
    "partial-without-text": (("2600", "partial", ""),),
    "resolved-with-text": (("2600", "resolved", "Some text."),),
    "unknown-id": (("2999", "resolved", ""),),
}
FAILING_MESSAGE = {
    "not-a-number": "row 1: observation id 'abc' is not a number",
    "listed-twice": "row 2: observation #2600 is listed twice",
    "unknown-outcome": "row 1: unknown outcome 'fixed' (expected resolved or partial)",
    "partial-without-text": "row 1: partial needs text in 'Still open'",
    "resolved-with-text": "row 1: resolved must leave 'Still open' empty",
    "unknown-id": "#2999 is not in the observation log",
}


@pytest.mark.parametrize("variant", list(FAILING_ROWS))
def test_ocl_fr_04_readiness_fails_on_each_malformed_row_and_unknown_id(
    tmp_path: Path, variant: str
) -> None:
    """[OCL-FR-04] [Tier C - Integration] Readiness fails on each malformed row and on an unknown id."""
    write_log(tmp_path, active=(2600,))
    repo = design_repo(tmp_path, "design", hld(table(*FAILING_ROWS[variant])))

    done = ds.readiness(repo)

    assert done.returncode == 1, done.stdout
    failures = [line for line in lines_of(done) if line.startswith("R7 FAIL")]
    assert failures == [f"R7 FAIL observations addressed: {FAILING_MESSAGE[variant]}"]
    assert lines_of(done)[-1].endswith("— FAIL")


def test_ocl_fr_04_the_audit_marks_a_malformed_table_without_changing_its_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[OCL-FR-04] [Tier C - Integration] The audit prints malformed for a bad table and still passes."""
    epic = completed_epic(
        tmp_path, monkeypatch, "audited", table(*FAILING_ROWS["unknown-outcome"])
    )

    done = audit(epic)

    assert done.returncode == 0, done.stdout
    assert printed_line(done) == f"{AUDIT_PREFIX}malformed"
    assert "Result: PASS" in lines_of(done)
    assert audit_receipt(epic)["result"] == "PASS"
    assert audit_receipt(epic)["observations_addressed"]["state"] == "malformed"


def test_ocl_fr_04_unknown_ids_fail_in_resolved_then_partial_ascending_order(
    tmp_path: Path,
) -> None:
    """[OCL-FR-04] [Tier C - Integration] Each unknown id is one failure, resolved ids first and both in ascending order."""
    write_log(tmp_path, active=(2700,))
    rows = (
        ("2902", "partial", PARTIAL_TEXT),
        ("2901", "resolved", ""),
        ("2900", "resolved", ""),
        ("2700", "resolved", ""),
    )
    repo = design_repo(tmp_path, "design", hld(table(*rows)))

    done = ds.readiness(repo)

    assert done.returncode == 1, done.stdout
    failures = [line for line in lines_of(done) if line.startswith("R7 FAIL")]
    assert failures == [
        f"R7 FAIL observations addressed: #{obs_id} is not in the observation log"
        for obs_id in ("2900", "2901", "2902")
    ]

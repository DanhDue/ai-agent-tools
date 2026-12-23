"""Integration tests for the Observations Addressed table and `obs-close-epic`.

Covers: OCL-HP-02, OCL-EC-02, OCL-ST-02, OCL-AR-02, OCL-FR-02.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
import importlib.util
from importlib.machinery import SourceFileLoader
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"

BODY = "**Issue:** Keep body verbatim.\n"
HEADER = "| Observation | Outcome | Still open |\n| :--- | :--- | :--- |"
PARTIAL_TEXT = "The check runs for Python tasks only."
ADDRESSED_FOR_BOTH = (("2600", "resolved", ""), ("2601", "partial", PARTIAL_TEXT))
NOT_FOUND = "obs-close-epic: #2999 is in neither observation-log/ nor archive/"


def _entry(obs_id: int, *, status: str = "open", parked_until: str = "") -> str:
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: Entry {obs_id}\n"
        f"status: {status}\n"
        "type: internal\n"
        "skill: [dev-lifecycle]\n"
        "proposes_skill: []\n"
        'siblings_checked: "dev-lifecycle-core: dev-lifecycle - shared"\n'
        "area: Observation tooling\n"
        "date: 2026-12-23\n"
        "session_context: Unit test context\n"
        f"parked_until:{' ' + parked_until if parked_until else ''}\n"
        "resolved:\n"
        "resolution:\n"
        'reference: "scripts/observation_log_tools.py:590"\n'
        "---\n\n"
        f"{BODY}"
    )


def _table(*rows: Sequence[str]) -> str:
    """Return the section body: the header, one separator and one line per row."""
    lines = ["| " + " | ".join(cells) + " |" for cells in rows]
    return "\n".join([HEADER, *lines])


def _hld(status: str, section_body: str | None) -> str:
    """Return an HLD whose Observations Addressed section sits between two others."""
    text = (
        "# Demo High-Level Design\n\n"
        "## Meta Data\n\n"
        "- **Epic name**: `demo`\n"
        f"- **Status**: {status}\n\n"
        "## Overview\n\nWhat the epic does.\n"
    )
    if section_body is not None:
        text += f"\n## Observations Addressed\n\n{section_body}\n"
    return text + "\n## Rollout\n\nHow it ships.\n"


def _clean_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the environment of a command: no ambient git variables, no pinned log."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
        and key not in {"D3NEXUS_OBS_LOG", "D3NEXUS_OBS_DIR"}
    }
    env.update(extra or {})
    return env


@dataclass(frozen=True)
class _Workspace:
    """A git repository on branch `main` and an observation log, both under tmp_path."""

    repo: Path
    log_dir: Path

    @property
    def archive(self) -> Path:
        return self.log_dir / "archive"

    def git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=_clean_env(),
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()

    def commit_hld(self, text: str, *, name: str = "demo.md") -> None:
        path = self.repo / ".devtool" / "epic" / "demo" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Add the demo HLD")

    def run(
        self,
        *args: str,
        via_bin: bool = False,
        pinned_by_env: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command in the repository; it reads the log named by `--log-dir`."""
        entry = D3NEXUS_BIN if via_bin else OBS_TOOLS_SCRIPT
        cmd = [sys.executable, str(entry), *args]
        env = _clean_env()
        if pinned_by_env is None:
            cmd += ["--log-dir", str(self.log_dir)]
        else:
            env["D3NEXUS_OBS_DIR"] = str(pinned_by_env)
        return subprocess.run(
            cmd, cwd=self.repo, env=env, capture_output=True, text=True, check=False
        )

    def snapshot(self) -> dict[str, bytes]:
        """Every file under the log, by relative name, with its bytes."""
        return {
            str(p.relative_to(self.log_dir)): p.read_bytes()
            for p in sorted(self.log_dir.rglob("*"))
            if p.is_file()
        }


def _workspace(root: Path, entries: Mapping[str, str]) -> _Workspace:
    repo = root / "repo"
    repo.mkdir(parents=True)
    ws = _Workspace(repo=repo, log_dir=root / "obs" / "observation-log")
    ws.git("init", "-q", "-b", "main")
    ws.git("config", "user.name", "Test Author")
    ws.git("config", "user.email", "author@example.invalid")
    ws.git("config", "commit.gpgsign", "false")
    (ws.log_dir / "archive").mkdir(parents=True)
    for name, text in entries.items():
        (ws.log_dir / name).write_text(text, encoding="utf-8")
    return ws


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Load `observation_log_tools.py` by path, as the readiness and audit scripts do."""
    name = "obs_tools_ocl_task_02"
    spec = importlib.util.spec_from_file_location(name, OBS_TOOLS_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    yield module


def _load_d3nexus_module() -> ModuleType:
    loader = SourceFileLoader("d3nexus_cli_ocl_task_02", str(D3NEXUS_BIN))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_ocl_hp_02_close_epic_closes_resolved_and_notes_partial(
    tmp_path: Path,
) -> None:
    """[OCL-HP-02] obs-close-epic closes the resolved id and notes the partial id of an epic whose HLD is Done on the base branch."""
    ws = _workspace(
        tmp_path,
        {
            "2600-resolved-entry.md": _entry(2600),
            "2601-partial-entry.md": _entry(2601),
        },
    )
    ws.commit_hld(_hld("Done", _table(*ADDRESSED_FOR_BOTH)))
    sha = ws.git("rev-parse", "--short", "main")
    partial_before = (ws.log_dir / "2601-partial-entry.md").read_text(encoding="utf-8")

    proc = ws.run("close-epic", "demo", "--base", "main")

    assert proc.returncode == 0, proc.stderr
    assert not (ws.log_dir / "2600-resolved-entry.md").exists()
    archived = (ws.archive / "2600-resolved-entry.md").read_text(encoding="utf-8")
    assert "status: actioned\n" in archived
    assert f'resolution: "Resolved by epic demo, on main at {sha}"\n' in archived
    partial = (ws.log_dir / "2601-partial-entry.md").read_text(encoding="utf-8")
    note = (
        f"**Status note ({date.today().isoformat()}, epic demo, {sha}):** "
        f"Partly delivered. Still open: {PARTIAL_TEXT}"
    )
    assert partial == partial_before.rstrip("\n") + f"\n\n{note}\n"
    assert "status: open\n" in partial
    printed_paths = [tok for tok in proc.stdout.split() if tok.startswith("/")]
    assert printed_paths, proc.stdout
    assert all(tok.startswith(str(tmp_path)) for tok in printed_paths), proc.stdout


def test_ocl_hp_02_close_epic_defaults_base_to_current_branch_and_reads_legacy_hld(
    tmp_path: Path,
) -> None:
    """[OCL-HP-02] without --base the command reads the current branch, and the legacy .en.md HLD name is read when the plain name is absent."""
    ws = _workspace(tmp_path, {"2600-resolved-entry.md": _entry(2600)})
    ws.commit_hld(
        _hld("done (landed)", _table(("#2600", "resolved", ""))), name="demo.en.md"
    )

    proc = ws.run("close-epic", "demo")

    assert proc.returncode == 0, proc.stderr
    assert (ws.archive / "2600-resolved-entry.md").is_file()
    assert "on main at " in (ws.archive / "2600-resolved-entry.md").read_text(
        encoding="utf-8"
    )


def test_ocl_ec_02_close_epic_declaring_none_needs_no_observation_log(
    tmp_path: Path,
) -> None:
    """[OCL-EC-02] obs-close-epic exits 0 with one line for an epic that declares None and does not need the observation log."""
    ws = _workspace(tmp_path, {})
    ws.commit_hld(_hld("Done", "None."))
    missing_obs_dir = tmp_path / "no-such-folder"

    proc = ws.run("close-epic", "demo", "--base", "main", pinned_by_env=missing_obs_dir)

    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == (
        "obs-close-epic: epic demo declares no observations; nothing to close\n"
    )
    assert proc.stderr == ""
    assert not missing_obs_dir.exists()


def test_ocl_st_02_close_epic_dry_run_changes_nothing_and_a_rerun_is_safe(
    tmp_path: Path,
) -> None:
    """[OCL-ST-02] obs-close-epic changes nothing on a dry run, is safe to run twice and leaves a parked partial entry parked."""
    ws = _workspace(
        tmp_path,
        {
            "2600-resolved-entry.md": _entry(2600),
            "2601-parked-entry.md": _entry(
                2601, status="parked", parked_until='"Upstream ships"'
            ),
        },
    )
    ws.commit_hld(
        _hld(
            "Done",
            _table(("2600", "resolved", ""), ("2601", "partial", "Rest is open.")),
        )
    )
    before = ws.snapshot()

    dry = ws.run("close-epic", "demo", "--base", "main", "--dry-run")

    assert dry.returncode == 0, dry.stderr
    assert ws.snapshot() == before
    assert "would close #2600" in dry.stdout
    assert "would note #2601" in dry.stdout

    first = ws.run("close-epic", "demo", "--base", "main")
    second = ws.run("close-epic", "demo", "--base", "main")
    third = ws.run("close-epic", "demo", "--base", "main")

    assert first.returncode == 0, first.stderr
    assert (ws.archive / "2600-resolved-entry.md").is_file()
    parked = (ws.log_dir / "2601-parked-entry.md").read_text(encoding="utf-8")
    assert "status: parked\n" in parked
    assert 'parked_until: "Upstream ships"\n' in parked
    assert second.returncode == 0, second.stderr
    assert "#2600 is already archived" in second.stdout
    assert "#2601 already has a status note of epic demo" in second.stdout
    assert third.returncode == 0, third.stderr
    assert parked.count("**Status note (") == 1
    assert (ws.log_dir / "2601-parked-entry.md").read_text(encoding="utf-8") == parked
    check = ws.run("obs-check")
    assert check.returncode == 0, check.stdout + check.stderr


def test_ocl_ar_02_close_epic_decides_from_the_base_branch_and_the_cli_routes_it(
    tmp_path: Path,
) -> None:
    """[OCL-AR-02] obs-close-epic decides from the base branch and never from the files of the checkout, and the kit CLI routes the command."""
    landed = _workspace(tmp_path / "landed", {"2600-resolved-entry.md": _entry(2600)})
    landed.commit_hld(_hld("Done", _table(("2600", "resolved", ""))))
    landed.git("checkout", "-q", "-b", "work")
    landed.commit_hld(_hld("In Progress", _table(("2600", "resolved", ""))))
    unlanded = _workspace(
        tmp_path / "unlanded", {"2600-resolved-entry.md": _entry(2600)}
    )
    unlanded.commit_hld(_hld("In Progress", _table(("2600", "resolved", ""))))
    (unlanded.repo / ".devtool" / "epic" / "demo" / "demo.md").write_text(
        _hld("Done", _table(("2600", "resolved", ""))), encoding="utf-8"
    )
    unlanded_before = unlanded.snapshot()

    via_cli = landed.run("obs-close-epic", "demo", "--base", "main", via_bin=True)
    refused = unlanded.run("close-epic", "demo", "--base", "main")

    assert via_cli.returncode == 0, via_cli.stderr
    assert (landed.archive / "2600-resolved-entry.md").is_file()
    assert refused.returncode == 2
    assert "Status" in refused.stderr
    assert unlanded.snapshot() == unlanded_before
    cli = _load_d3nexus_module()
    keys = list(cli.SUBCOMMANDS)
    assert keys == sorted(keys)
    assert cli.SUBCOMMANDS["obs-close-epic"] == "scripts/observation_log_tools.py"
    assert cli.SUBCOMMAND_PREFIX_ARGS["obs-close-epic"] == ["close-epic"]
    assert (
        keys.index("obs-close") < keys.index("obs-close-epic") < keys.index("obs-new")
    )


def test_ocl_ar_02_hld_status_reads_the_first_status_line_without_emphasis(
    tools: ModuleType,
) -> None:
    """[OCL-AR-02] hld_status returns the first Meta Data Status value with emphasis marks removed, and an empty string without the line."""
    assert tools.hld_status(_hld("Done", None)) == "Done"
    assert tools.hld_status("- **Status**: **Done**\n") == "Done"
    assert tools.hld_status("- **Status**:   _`Done`_  \n") == "Done"
    assert tools.hld_status("- **Status**: In Progress\n- **Status**: Done\n") == (
        "In Progress"
    )
    assert tools.hld_status("Status: Done\n- Status: Done\n") == ""
    assert tools.hld_status("") == ""


def test_ocl_st_02_observation_state_names_active_archived_and_missing(
    tmp_path: Path, tools: ModuleType
) -> None:
    """[OCL-ST-02] observation_state tells an active, an archived and an absent id apart and skips Vietnamese mirrors."""
    ws = _workspace(
        tmp_path,
        {"2600-active-entry.md": _entry(2600), "2602-mirror-only.vi.md": _entry(2602)},
    )
    (ws.archive / "2601-archived-entry.md").write_text(_entry(2601), encoding="utf-8")
    (ws.archive / "2602-archived-mirror.vi.md").write_text("x", encoding="utf-8")

    assert tools.observation_state(ws.log_dir, 2600) == "active"
    assert tools.observation_state(ws.log_dir, 2601) == "archived"
    assert tools.observation_state(ws.log_dir, 2602) == "missing"
    assert tools.observation_state(ws.log_dir, 2999) == "missing"
    assert tools.observation_state(tmp_path / "no-log", 2600) == "missing"


def test_ocl_ar_02_pinned_log_dir_follows_the_resolver_and_needs_a_directory(
    tmp_path: Path, tools: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[OCL-AR-02] pinned_log_dir returns the directory the resolver names when it exists, else None."""
    monkeypatch.delenv("D3NEXUS_OBS_LOG", raising=False)
    monkeypatch.setenv("D3NEXUS_OBS_DIR", str(tmp_path / "obs"))
    assert tools.pinned_log_dir() is None

    (tmp_path / "obs" / "observation-log").mkdir(parents=True)
    assert tools.pinned_log_dir() == tmp_path / "obs" / "observation-log"

    other = tmp_path / "other-log"
    other.mkdir()
    monkeypatch.setenv("D3NEXUS_OBS_LOG", str(other))
    assert tools.pinned_log_dir() == other


@pytest.mark.parametrize(
    ("body", "resolved", "partial"),
    [
        ("None.", (), ()),
        (_table(("2505", "resolved", "")), (2505,), ()),
        (
            _table(("#2505", "resolved", ""), (" 2506 ", "partial", "  Rest open.  ")),
            (2505,),
            ((2506, "Rest open."),),
        ),
        (
            "\n" + _table(("2505", "resolved", ""), ("2506", "resolved", "")) + "\n\n",
            (2505, 2506),
            (),
        ),
    ],
)
def test_ocl_hp_02_parser_returns_the_declared_ids(
    tools: ModuleType,
    body: str,
    resolved: tuple[int, ...],
    partial: tuple[tuple[int, str], ...],
) -> None:
    """[OCL-HP-02] parse_observations_addressed returns the declared ids for a table and for None."""
    result = tools.parse_observations_addressed(_hld("Done", body))

    assert result.declared is True
    assert result.errors == ()
    assert result.resolved == resolved
    assert result.partial == partial


def test_ocl_ec_02_parser_finds_the_section_only_as_a_heading_outside_a_fence(
    tools: ModuleType,
) -> None:
    """[OCL-EC-02] the section is the exact heading line outside a fenced code block, and a missing section is not declared."""
    missing = tools.parse_observations_addressed(_hld("Done", None))
    fenced = tools.parse_observations_addressed(
        "# T\n\n```markdown\n## Observations Addressed\n\nNone.\n```\n\n## Next\n"
    )
    near = tools.parse_observations_addressed(
        "## Observations Addressed (draft)\n\nNone.\n"
    )
    ends_in_fence = tools.parse_observations_addressed(
        "## Observations Addressed\n\nNone.\n\n~~~\n## Not a heading\n~~~\n"
    )
    at_end = tools.parse_observations_addressed("## Observations Addressed\nNone.")

    for result in (missing, fenced, near):
        assert result.declared is False
        assert (result.resolved, result.partial, result.errors) == ((), (), ())
    assert ends_in_fence.declared is True
    assert ends_in_fence.errors == (
        "section body must be 'None.' or one table with the header "
        "'Observation | Outcome | Still open'",
    )
    assert at_end.declared is True and at_end.errors == ()


BAD_BODY = (
    "section body must be 'None.' or one table with the header "
    "'Observation | Outcome | Still open'"
)


@pytest.mark.parametrize(
    ("body", "errors"),
    [
        ("See below.", (BAD_BODY,)),
        ("None.\nMore text.", (BAD_BODY,)),
        (HEADER, (BAD_BODY,)),
        (
            "| Id | Outcome | Still open |\n| :-- | :-- | :-- |\n| 1 | resolved | |",
            (BAD_BODY,),
        ),
        (HEADER.replace("| :--- | :--- | :--- |", "| 1 | 2 | 3 |"), (BAD_BODY,)),
        (_table(("2600", "resolved", "")) + "\nAfter the table.", (BAD_BODY,)),
        (
            "| 2600 | resolved |  |",
            (BAD_BODY,),
        ),
        (
            HEADER + "\n| 2600 | resolved |",
            ("row 1: expected 3 cells",),
        ),
        (
            _table(("abc", "resolved", "")),
            ("row 1: observation id 'abc' is not a number",),
        ),
        (
            _table(("2600", "resolved", ""), ("#2600", "resolved", "")),
            ("row 2: observation #2600 is listed twice",),
        ),
        (
            _table(("2600", "fixed", "")),
            ("row 1: unknown outcome 'fixed' (expected resolved or partial)",),
        ),
        (
            _table(("2600", "partial", " ")),
            ("row 1: partial needs text in 'Still open'",),
        ),
        (
            _table(("2600", "resolved", "Some text.")),
            ("row 1: resolved must leave 'Still open' empty",),
        ),
        (
            _table(
                ("2600", "resolved", ""), ("x", "fixed", ""), ("2601", "partial", "")
            ),
            (
                "row 2: observation id 'x' is not a number",
                "row 2: unknown outcome 'fixed' (expected resolved or partial)",
                "row 3: partial needs text in 'Still open'",
            ),
        ),
    ],
)
def test_ocl_fr_02_parser_reports_one_error_for_each_malformed_form(
    tools: ModuleType, body: str, errors: tuple[str, ...]
) -> None:
    """[OCL-FR-02] parse_observations_addressed records the contract's error for each malformed form and returns no ids."""
    result = tools.parse_observations_addressed(_hld("Done", body))

    assert result.declared is True
    assert result.errors == errors
    assert result.resolved == () and result.partial == ()


def _log_with_open_2600() -> dict[str, str]:
    return {"2600-open-entry.md": _entry(2600)}


def _refusal_cases() -> list[pytest.ParameterSet]:
    def case(
        name: str,
        stderr: str,
        *,
        hld: str | None,
        base: str = "main",
        epic: str = "demo",
        entries: Mapping[str, str] | None = None,
    ) -> pytest.ParameterSet:
        log = {**_log_with_open_2600(), **(entries or {})}
        return pytest.param(hld, base, epic, log, stderr, id=name)

    def one_row(*cells: str, status: str = "Done") -> str:
        return _hld(status, _table(cells))

    return [
        case(
            "epic-branch-base",
            "obs-close-epic: base 'epic/demo' is an epic branch; pass the branch the epic landed on",
            hld=one_row("2600", "resolved", ""),
            base="epic/demo",
        ),
        case(
            "no-hld-on-base",
            "obs-close-epic: no HLD for epic ghost on main",
            hld=one_row("2600", "resolved", ""),
            epic="ghost",
        ),
        case(
            "unknown-base",
            "obs-close-epic: no HLD for epic demo on nowhere",
            hld=one_row("2600", "resolved", ""),
            base="nowhere",
        ),
        case(
            "not-landed",
            "obs-close-epic: Status of epic demo on main is 'In Progress'; the epic has not landed on main",
            hld=one_row("2600", "resolved", "", status="In Progress"),
        ),
        case(
            "no-section",
            "obs-close-epic: the HLD of epic demo on main has no '## Observations Addressed' section",
            hld=_hld("Done", None),
        ),
        case(
            "prose-body", f"obs-close-epic: {BAD_BODY}", hld=_hld("Done", "See below.")
        ),
        case(
            "two-cells",
            "obs-close-epic: row 1: expected 3 cells",
            hld=_hld("Done", HEADER + "\n| 2600 | resolved |"),
        ),
        case(
            "id-not-a-number",
            "obs-close-epic: row 1: observation id 'abc' is not a number",
            hld=one_row("abc", "resolved", ""),
        ),
        case(
            "id-listed-twice",
            "obs-close-epic: row 2: observation #2600 is listed twice",
            hld=_hld(
                "Done", _table(("2600", "resolved", ""), ("2600", "resolved", ""))
            ),
        ),
        case(
            "unknown-outcome",
            "obs-close-epic: row 1: unknown outcome 'fixed' (expected resolved or partial)",
            hld=one_row("2600", "fixed", ""),
        ),
        case(
            "partial-without-text",
            "obs-close-epic: row 1: partial needs text in 'Still open'",
            hld=one_row("2600", "partial", ""),
        ),
        case(
            "resolved-with-text",
            "obs-close-epic: row 1: resolved must leave 'Still open' empty",
            hld=one_row("2600", "resolved", "Some text."),
        ),
        case(
            "id-in-neither-directory",
            NOT_FOUND,
            hld=one_row("2999", "resolved", ""),
        ),
        case(
            "valid-row-beside-missing-id",
            NOT_FOUND,
            hld=_hld(
                "Done", _table(("2600", "resolved", ""), ("2999", "partial", "x"))
            ),
        ),
        case(
            "id-shared-by-two-files",
            "obs-close-epic: observation id 2600 is shared by 2600-open-entry.md, "
            "2600-twin-entry.md; renumber all but one before closing",
            hld=one_row("2600", "partial", "Rest."),
            entries={"2600-twin-entry.md": _entry(2600)},
        ),
        case(
            "partial-file-without-frontmatter",
            "obs-close-epic: 2601-bare-entry.md: missing YAML frontmatter",
            hld=_hld(
                "Done", _table(("2600", "resolved", ""), ("2601", "partial", "x"))
            ),
            entries={"2601-bare-entry.md": "No frontmatter here.\n"},
        ),
    ]


@pytest.mark.parametrize(("hld", "base", "epic", "entries", "stderr"), _refusal_cases())
def test_ocl_fr_02_close_epic_refuses_each_invalid_input_and_changes_nothing(
    tmp_path: Path,
    hld: str | None,
    base: str,
    epic: str,
    entries: Mapping[str, str],
    stderr: str,
) -> None:
    """[OCL-FR-02] obs-close-epic refuses each invalid input with exit 2 and changes nothing."""
    ws = _workspace(tmp_path, entries)
    if hld is not None:
        ws.commit_hld(hld)
    before = ws.snapshot()

    proc = ws.run("close-epic", epic, "--base", base)

    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert stderr in proc.stderr.splitlines()
    assert all(line.startswith("obs-close-epic: ") for line in proc.stderr.splitlines())
    assert proc.stdout == ""
    assert ws.snapshot() == before


def test_ocl_fr_02_close_epic_refuses_a_detached_head_without_a_base(
    tmp_path: Path,
) -> None:
    """[OCL-FR-02] obs-close-epic refuses a detached HEAD when no --base is given, and outside a git repository."""
    ws = _workspace(tmp_path / "repo-root", _log_with_open_2600())
    ws.commit_hld(_hld("Done", _table(("2600", "resolved", ""))))
    ws.git("checkout", "-q", "--detach")
    before = ws.snapshot()
    elsewhere = tmp_path / "not-a-repository"
    elsewhere.mkdir()

    detached = ws.run("close-epic", "demo")
    outside = subprocess.run(
        [
            sys.executable,
            str(OBS_TOOLS_SCRIPT),
            "close-epic",
            "demo",
            "--base",
            "main",
            "--log-dir",
            str(ws.log_dir),
        ],
        cwd=elsewhere,
        env=_clean_env({"GIT_CEILING_DIRECTORIES": str(tmp_path)}),
        capture_output=True,
        text=True,
        check=False,
    )

    assert detached.returncode == 2
    assert "obs-close-epic: HEAD is detached" in detached.stderr
    assert outside.returncode == 2
    assert "obs-close-epic: not inside a git repository" in outside.stderr
    assert ws.snapshot() == before

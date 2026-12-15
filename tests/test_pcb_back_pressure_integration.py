"""Integration tests for `scripts/back_pressure.py` and `bin/d3nexus back-pressure`."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import dtrp_support
import pcb_support
import pytest
import vint_support

STOP_LINE = (
    "BACK_PRESSURE: status=stop awaiting=? limit=? tier=? epics=? release=none\n"
)
STRICT_CHARTER_TEXT = pcb_support.charter_text(tier="client-production")
D3NEXUS_BIN = pcb_support.KIT_ROOT / "bin" / "d3nexus"
MD_HEADER = (
    "# Gate Approval Ledger (Permanent)\n\n"
    "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _subdir(base: Path, name: str) -> Path:
    path = base / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _md_row(
    *,
    timestamp: str,
    epic: str,
    gate: str | int = 4,
    commit: str = "abc1234",
    approved: str = "Gate 4 passed",
    deviations: str = "",
    by: str = "developer",
) -> str:
    return f"| {timestamp} | {epic} | {gate} | {commit} | {approved} | {deviations} | {by} |\n"


@pytest.fixture(scope="module")
def oss_queue_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(tmp_path_factory.mktemp("pcb_oss_queue"))


@pytest.fixture(scope="module")
def strict_queue_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(
        tmp_path_factory.mktemp("pcb_strict_queue"),
        charter=STRICT_CHARTER_TEXT,
    )


@pytest.fixture(scope="module")
def below_limit_oss_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(
        tmp_path_factory.mktemp("pcb_below_limit_oss"),
        statuses={"alpha": "Packaged", "beta": "Packaged", "gamma": "Done"},
    )


@pytest.fixture(scope="module")
def no_charter_queue_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(
        tmp_path_factory.mktemp("pcb_no_charter_queue"),
        charter=None,
    )


@pytest.fixture(scope="module")
def empty_no_charter_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(
        tmp_path_factory.mktemp("pcb_empty_no_charter"),
        charter=None,
        statuses={},
        ledger=[],
    )


@pytest.fixture(scope="module")
def invalid_charter_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return pcb_support.queue_repo(
        tmp_path_factory.mktemp("pcb_invalid_charter"),
        charter="not json",
    )


def test_pcb_hp_06_a_queue_below_the_limit_is_ok(below_limit_oss_repo: Path) -> None:
    """[PCB-HP-06] [Tier C - Integration] A queue below the limit is ok."""
    res = pcb_support.run_back_pressure(below_limit_oss_repo, "--epic", "demo")
    assert res.returncode == 0, res.stderr
    assert (
        res.stdout
        == "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=oss epics=alpha,beta release=none\n"
    )


def test_pcb_hp_07_a_full_queue_warns_on_a_lenient_tier(oss_queue_repo: Path) -> None:
    """[PCB-HP-07] [Tier C - Integration] A full queue warns on a lenient tier."""
    res = pcb_support.run_back_pressure(oss_queue_repo, "--epic", "demo")
    assert res.returncode == 0, res.stderr
    assert (
        res.stdout == "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss "
        "epics=alpha,beta,gamma release=none\n"
    )


def test_pcb_hp_08_a_full_queue_stops_on_the_strict_tier(
    strict_queue_repo: Path,
) -> None:
    """[PCB-HP-08] [Tier C - Integration] A full queue stops on the strict tier."""
    res = pcb_support.run_back_pressure(strict_queue_repo, "--epic", "demo")
    assert res.returncode == 2
    assert (
        res.stdout
        == "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=client-production "
        "epics=alpha,beta,gamma release=none\n"
    )


def test_pcb_hp_09_role_1_0_releases_a_stop_for_one_epic(tmp_path: Path) -> None:
    """[PCB-HP-09] [Tier C - Integration] Role 1.0 releases a stop for one epic."""
    repo = pcb_support.queue_repo(tmp_path, charter=STRICT_CHARTER_TEXT)
    expected = (
        "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production "
        "epics=alpha,beta,gamma release=recorded\n"
    )

    rel = pcb_support.run_back_pressure(
        repo,
        "--epic",
        "demo",
        "--release",
        "--confirm-text",
        "Proceed with demo",
    )
    assert rel.returncode == 0, rel.stderr
    assert rel.stdout == expected

    releases_path = repo / ".devtool" / "state" / "back_pressure_releases.jsonl"
    lines = [
        line
        for line in releases_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["epic"] == "demo"
    assert record["awaiting"] == ["alpha", "beta", "gamma"]
    assert record["confirm_text"] == "Proceed with demo"
    assert isinstance(record.get("timestamp"), str) and record["timestamp"]

    again = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert again.returncode == 0, again.stderr
    assert again.stdout == expected


def test_pcb_ec_08_the_count_skips_revoked_landed_and_opening_epics_and_keeps_an_epic_with_no_hld(
    tmp_path: Path,
) -> None:
    """[PCB-EC-08] [Tier C - Integration] The count skips revoked, landed and opening epics and keeps an epic with no HLD."""
    entries = [
        pcb_support.ledger_entry("alpha"),
        pcb_support.ledger_entry("beta"),
        pcb_support.ledger_entry("gamma"),
        pcb_support.ledger_entry("beta", revoked=True),
        pcb_support.ledger_entry("delta"),
        pcb_support.ledger_entry("ghost"),
        pcb_support.ledger_entry("eps-ilon"),
        pcb_support.ledger_entry("the_ta"),
        pcb_support.ledger_entry("the-ta", revoked=True),
        pcb_support.ledger_entry("kappa"),
        pcb_support.ledger_entry("demo"),
    ]
    repo = pcb_support.queue_repo(
        tmp_path,
        statuses={
            "alpha": "Packaged",
            "beta": "Packaged",
            "gamma": "Packaged",
            "delta": "done — released",
            "eps_ilon": "Packaged",
            "the_ta": "Packaged",
        },
        ledger=entries,
    )
    kappa_hld = repo / ".devtool" / "epic" / "kappa" / "kappa.md"
    kappa_hld.parent.mkdir(parents=True, exist_ok=True)
    kappa_hld.write_text("# kappa\n\n**Status:** `Done`\n", encoding="utf-8")

    res = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert res.returncode == 0, res.stderr
    assert (
        res.stdout == "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss "
        "epics=alpha,eps-ilon,gamma,ghost release=none\n"
    )


def test_pcb_ec_09_without_a_charter_the_defaults_apply_and_the_tier_is_none(
    no_charter_queue_repo: Path,
    empty_no_charter_repo: Path,
) -> None:
    """[PCB-EC-09] [Tier C - Integration] Without a charter the defaults apply and the tier is none."""
    res_full = pcb_support.run_back_pressure(no_charter_queue_repo, "--epic", "demo")
    assert res_full.returncode == 0, res_full.stderr
    assert (
        res_full.stdout == "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=none "
        "epics=alpha,beta,gamma release=none\n"
    )

    res_empty = pcb_support.run_back_pressure(empty_no_charter_repo, "--epic", "demo")
    assert res_empty.returncode == 0, res_empty.stderr
    assert (
        res_empty.stdout == "BACK_PRESSURE: status=ok awaiting=0 limit=3 tier=none "
        "epics=none release=none\n"
    )


def test_pcb_st_01_landing_an_epic_frees_a_place_in_the_queue(tmp_path: Path) -> None:
    """[PCB-ST-01] [Tier C - Integration] Landing an epic frees a place in the queue."""
    repo = pcb_support.queue_repo(tmp_path, charter=STRICT_CHARTER_TEXT)
    before = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert before.returncode == 2

    alpha_hld = repo / ".devtool" / "epic" / "alpha" / "alpha.md"
    alpha_hld.write_text(
        alpha_hld.read_text(encoding="utf-8").replace(
            "- **Status**: Packaged", "- **Status**: Done"
        ),
        encoding="utf-8",
    )

    after = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert after.returncode == 0, after.stderr
    assert (
        after.stdout
        == "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=client-production "
        "epics=beta,gamma release=none\n"
    )


def test_pcb_st_02_a_release_stops_matching_when_another_epic_joins_the_queue(
    tmp_path: Path,
) -> None:
    """[PCB-ST-02] [Tier C - Integration] A release stops matching when another epic joins the queue."""
    repo = pcb_support.queue_repo(tmp_path, charter=STRICT_CHARTER_TEXT)
    rel = pcb_support.run_back_pressure(
        repo,
        "--epic",
        "demo",
        "--release",
        "--confirm-text",
        "Proceed with demo",
    )
    assert rel.returncode == 0, rel.stderr

    zeta_hld = repo / ".devtool" / "epic" / "zeta" / "zeta.md"
    zeta_hld.parent.mkdir(parents=True, exist_ok=True)
    zeta_hld.write_text("# zeta\n\n- **Status**: Packaged\n", encoding="utf-8")
    ledger_path = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(pcb_support.ledger_entry("zeta")) + "\n")

    after = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert after.returncode == 2
    assert (
        after.stdout
        == "BACK_PRESSURE: status=stop awaiting=4 limit=3 tier=client-production "
        "epics=alpha,beta,gamma,zeta release=none\n"
    )


def test_pcb_st_03_a_release_is_refused_when_the_queue_is_not_full(
    below_limit_oss_repo: Path,
    strict_queue_repo: Path,
) -> None:
    """[PCB-ST-03] [Tier C - Integration] A release is refused when the queue is not full."""
    res_ok = pcb_support.run_back_pressure(
        below_limit_oss_repo,
        "--epic",
        "demo",
        "--release",
        "--confirm-text",
        "Proceed",
    )
    assert res_ok.returncode == 2
    assert "nothing to release" in res_ok.stderr
    assert (
        res_ok.stdout
        == "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=oss epics=alpha,beta release=none\n"
    )
    assert not (
        below_limit_oss_repo / ".devtool" / "state" / "back_pressure_releases.jsonl"
    ).exists()

    res_no_text = pcb_support.run_back_pressure(
        strict_queue_repo,
        "--epic",
        "demo",
        "--release",
    )
    assert res_no_text.returncode == 2
    assert "--confirm-text" in res_no_text.stderr
    assert (
        res_no_text.stdout
        == "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=client-production "
        "epics=alpha,beta,gamma release=none\n"
    )
    assert not (
        strict_queue_repo / ".devtool" / "state" / "back_pressure_releases.jsonl"
    ).exists()


def test_pcb_st_04_arming_full_auto_turns_a_warning_into_a_stop(tmp_path: Path) -> None:
    """[PCB-ST-04] [Tier C - Integration] Arming Full Auto turns a warning into a stop."""
    repo = pcb_support.queue_repo(tmp_path)
    before = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert before.returncode == 0
    assert "status=warn" in before.stdout

    dtrp_support.arm_full_auto(repo)

    after = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert after.returncode == 2
    assert (
        after.stdout == "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=oss "
        "epics=alpha,beta,gamma release=none\n"
    )


def test_pcb_st_09_a_release_recorded_after_a_halt_lets_the_re_armed_run_pass(
    tmp_path: Path,
) -> None:
    """[PCB-ST-09] [Tier C - Integration] A release recorded after a halt lets the re-armed run pass."""
    oss_repo = pcb_support.queue_repo(_subdir(tmp_path, "oss_case"))
    expected_oss = (
        "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss "
        "epics=alpha,beta,gamma release=recorded\n"
    )
    rel = pcb_support.run_back_pressure(
        oss_repo,
        "--epic",
        "demo",
        "--release",
        "--confirm-text",
        "Proceed with demo",
    )
    assert rel.returncode == 0, rel.stderr
    assert rel.stdout == expected_oss

    dtrp_support.arm_full_auto(oss_repo)
    armed = pcb_support.run_back_pressure(oss_repo, "--epic", "demo")
    assert armed.returncode == 0, armed.stderr
    assert armed.stdout == expected_oss

    strict_repo = pcb_support.queue_repo(
        _subdir(tmp_path, "strict_case"), charter=STRICT_CHARTER_TEXT
    )
    rel_slug = pcb_support.run_back_pressure(
        strict_repo,
        "--epic",
        "my-epic",
        "--release",
        "--confirm-text",
        "Proceed with my-epic",
    )
    assert rel_slug.returncode == 0, rel_slug.stderr

    other_spelling = pcb_support.run_back_pressure(strict_repo, "--epic", "my_epic")
    assert other_spelling.returncode == 0, other_spelling.stderr
    assert (
        other_spelling.stdout
        == "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production "
        "epics=alpha,beta,gamma release=recorded\n"
    )


def test_pcb_ar_09_the_back_pressure_command_reads_and_never_writes_the_ledger(
    strict_queue_repo: Path,
    tmp_path: Path,
) -> None:
    """[PCB-AR-09] [Tier C - Integration] The back-pressure command reads and never writes the ledger."""
    jsonl_path = strict_queue_repo / ".devtool" / "state" / "gate_ledger.jsonl"
    md_path = strict_queue_repo / ".devtool" / "GATE_LEDGER.md"
    before_jsonl = jsonl_path.read_bytes()
    before_md = md_path.read_bytes() if md_path.exists() else None

    res_strict = pcb_support.run_back_pressure(strict_queue_repo, "--epic", "demo")
    assert res_strict.returncode == 2
    assert jsonl_path.read_bytes() == before_jsonl
    assert (md_path.read_bytes() if md_path.exists() else None) == before_md
    assert not (
        strict_queue_repo / ".devtool" / "state" / "pending_decision.json"
    ).exists()
    assert "BACK_PRESSURE:" not in res_strict.stderr

    md_only_repo = pcb_support.queue_repo(_subdir(tmp_path, "md_only"), ledger=[])
    md_only_jsonl = md_only_repo / ".devtool" / "state" / "gate_ledger.jsonl"
    assert not md_only_jsonl.exists()
    (md_only_repo / ".devtool" / "GATE_LEDGER.md").write_text(
        MD_HEADER
        + _md_row(timestamp="2026-12-14T10:00:01Z", epic="alpha")
        + _md_row(timestamp="2026-12-14T10:00:02Z", epic="beta")
        + _md_row(timestamp="2026-12-14T10:00:03Z", epic="gamma"),
        encoding="utf-8",
    )
    res_md = pcb_support.run_back_pressure(md_only_repo, "--epic", "demo")
    assert res_md.returncode == 0, res_md.stderr
    assert res_md.stdout.startswith("BACK_PRESSURE: status=warn awaiting=3")
    assert not md_only_jsonl.exists()

    merge_repo = pcb_support.queue_repo(
        _subdir(tmp_path, "merge_case"),
        statuses={
            "alpha": "Packaged",
            "beta": "Packaged",
            "gamma": "Packaged",
            "zeta": "Packaged",
        },
        ledger=[
            pcb_support.ledger_entry("alpha"),
            pcb_support.ledger_entry("beta"),
            pcb_support.ledger_entry("gamma"),
        ],
    )
    merge_jsonl = merge_repo / ".devtool" / "state" / "gate_ledger.jsonl"
    merge_md = merge_repo / ".devtool" / "GATE_LEDGER.md"
    merge_md.write_text(
        MD_HEADER + _md_row(timestamp="2026-12-14T11:00:00Z", epic="zeta"),
        encoding="utf-8",
    )
    before_merge_jsonl = merge_jsonl.read_bytes()
    before_merge_md = merge_md.read_bytes()

    res_merge = pcb_support.run_back_pressure(merge_repo, "--epic", "demo")
    assert res_merge.returncode == 0, res_merge.stderr
    assert (
        res_merge.stdout == "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss "
        "epics=alpha,beta,gamma,zeta release=none\n"
    )
    assert merge_jsonl.read_bytes() == before_merge_jsonl
    assert merge_md.read_bytes() == before_merge_md


def test_pcb_fr_03_an_invalid_charter_stops_the_queue_check_and_cannot_be_released(
    invalid_charter_repo: Path,
) -> None:
    """[PCB-FR-03] [Tier C - Integration] An invalid charter stops the queue check and cannot be released."""
    res = pcb_support.run_back_pressure(invalid_charter_repo, "--epic", "demo")
    assert res.returncode == 2
    assert res.stdout == STOP_LINE
    assert "charter is not valid JSON" in res.stderr

    rel = pcb_support.run_back_pressure(
        invalid_charter_repo,
        "--epic",
        "demo",
        "--release",
        "--confirm-text",
        "Proceed",
    )
    assert rel.returncode == 2
    assert rel.stdout == STOP_LINE
    assert not (
        invalid_charter_repo / ".devtool" / "state" / "back_pressure_releases.jsonl"
    ).exists()


def test_pcb_fr_04_a_malformed_ledger_line_stops_the_queue_check(
    tmp_path: Path,
) -> None:
    """[PCB-FR-04] [Tier C - Integration] A malformed ledger line stops the queue check."""
    repo_bad_jsonl = pcb_support.queue_repo(_subdir(tmp_path, "bad_jsonl"))
    jsonl_path = repo_bad_jsonl / ".devtool" / "state" / "gate_ledger.jsonl"
    lines = jsonl_path.read_text(encoding="utf-8").splitlines()
    lines[2] = "not json"
    jsonl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res_jsonl = pcb_support.run_back_pressure(repo_bad_jsonl, "--epic", "demo")
    assert res_jsonl.returncode == 2
    assert res_jsonl.stdout == STOP_LINE
    assert "gate ledger: line 3 is not a JSON object" in res_jsonl.stderr

    repo_bad_rel = pcb_support.queue_repo(
        _subdir(tmp_path, "bad_releases"), charter=STRICT_CHARTER_TEXT
    )
    (repo_bad_rel / ".devtool" / "state" / "back_pressure_releases.jsonl").write_text(
        "not json\n", encoding="utf-8"
    )
    res_rel = pcb_support.run_back_pressure(repo_bad_rel, "--epic", "demo")
    assert res_rel.returncode == 2
    assert res_rel.stdout == STOP_LINE
    assert "releases: line 1 is not a JSON object" in res_rel.stderr

    repo_bad_md = pcb_support.queue_repo(_subdir(tmp_path, "bad_md"), ledger=[])
    (repo_bad_md / ".devtool" / "GATE_LEDGER.md").write_text(
        MD_HEADER
        + _md_row(timestamp="2026-12-14T10:00:01Z", epic="alpha", gate="four"),
        encoding="utf-8",
    )
    res_md = pcb_support.run_back_pressure(repo_bad_md, "--epic", "demo")
    assert res_md.returncode == 2
    assert res_md.stdout == STOP_LINE
    assert (
        "gate ledger: GATE_LEDGER.md holds a row that cannot be read" in res_md.stderr
    )

    repo_no_gate = pcb_support.queue_repo(_subdir(tmp_path, "missing_gate"))
    no_gate_jsonl = repo_no_gate / ".devtool" / "state" / "gate_ledger.jsonl"
    with no_gate_jsonl.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"timestamp": "2026-12-14T12:00:00Z", "epic": "zeta"}) + "\n"
        )
    res_no_gate = pcb_support.run_back_pressure(repo_no_gate, "--epic", "demo")
    assert res_no_gate.returncode == 2
    assert res_no_gate.stdout == STOP_LINE
    assert "gate ledger: line 4 lacks a valid epic or gate" in res_no_gate.stderr


def test_pcb_fr_07_outside_a_git_repository_the_queue_check_stops(
    tmp_path: Path,
) -> None:
    """[PCB-FR-07] [Tier C - Integration] Outside a git repository the queue check stops."""
    outside = tmp_path / "outside"
    outside.mkdir()
    res = pcb_support.run_back_pressure(outside, "--epic", "demo")
    assert res.returncode == 2
    assert res.stdout == STOP_LINE
    assert "not inside a git repository" in res.stderr


@pytest.mark.parametrize(
    ("extra_entry", "expected_error"),
    [
        (
            {"timestamp": "2026-12-14T12:00:00Z", "epic": "zeta", "gate": True},
            "gate ledger: line 4 lacks a valid epic or gate",
        ),
        (
            {"timestamp": "2026-12-14T12:00:00Z", "epic": "zeta", "gate": "\u0664"},
            "gate ledger: line 4 lacks a valid epic or gate",
        ),
        (
            {"timestamp": "2026-12-14T12:00:00Z", "epic": "", "gate": 4},
            "gate ledger: line 4 lacks a valid epic or gate",
        ),
    ],
)
def test_jsonl_rejects_invalid_epic_or_gate_variants(
    tmp_path: Path,
    extra_entry: dict[str, object],
    expected_error: str,
) -> None:
    repo = pcb_support.queue_repo(tmp_path)
    jsonl_path = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    with jsonl_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(extra_entry) + "\n")
    res = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert res.returncode == 2
    assert res.stdout == STOP_LINE
    assert expected_error in res.stderr


def test_markdown_ledger_rejects_empty_epic_cell(tmp_path: Path) -> None:
    repo = pcb_support.queue_repo(tmp_path, ledger=[])
    (repo / ".devtool" / "GATE_LEDGER.md").write_text(
        MD_HEADER + _md_row(timestamp="2026-12-14T10:00:01Z", epic="", gate=4),
        encoding="utf-8",
    )
    res = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert res.returncode == 2
    assert res.stdout == STOP_LINE
    assert "gate ledger: GATE_LEDGER.md holds a row that cannot be read" in res.stderr


def test_d3nexus_wrapper_maps_back_pressure(oss_queue_repo: Path) -> None:
    res = subprocess.run(
        [sys.executable, str(D3NEXUS_BIN), "back-pressure", "--epic", "demo"],
        cwd=oss_queue_repo,
        env=pcb_support._subprocess_env(oss_queue_repo.parent),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert (
        res.stdout == "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss "
        "epics=alpha,beta,gamma release=none\n"
    )


def test_worktree_reads_primary_checkout_ledger_and_hld(tmp_path: Path) -> None:
    repo = pcb_support.queue_repo(tmp_path)
    worktree = tmp_path / "wt"
    vint_support.git(repo, "worktree", "add", "-q", "-b", "epic/demo", str(worktree))
    res = pcb_support.run_back_pressure(worktree, "--epic", "demo")
    assert res.returncode == 0, res.stderr
    assert (
        res.stdout == "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss "
        "epics=alpha,beta,gamma release=none\n"
    )


@pytest.mark.parametrize(
    ("filename", "body", "expected_landed"),
    [
        ("zeta.en.md", "# zeta\n\n- **Status**: Done\n", True),
        ("zeta.md", "# zeta\n\n| **Status** | Done |\n", True),
        ("zeta.md", '# zeta\n\nStatus: "Done"\n', True),
        ("zeta.md", "# zeta\n\nNo status line here.\n", False),
    ],
)
def test_has_landed_hld_variants_and_ascii_string_gate(
    tmp_path: Path,
    filename: str,
    body: str,
    expected_landed: bool,
) -> None:
    entry = dict(pcb_support.ledger_entry("zeta"))
    entry["gate"] = "4"
    repo = pcb_support.queue_repo(tmp_path, statuses={}, ledger=[entry])
    hld = repo / ".devtool" / "epic" / "zeta" / filename
    hld.parent.mkdir(parents=True, exist_ok=True)
    hld.write_text(body, encoding="utf-8")

    res = pcb_support.run_back_pressure(repo, "--epic", "demo")
    assert res.returncode == 0, res.stderr
    if expected_landed:
        assert (
            res.stdout == "BACK_PRESSURE: status=ok awaiting=0 limit=3 tier=oss "
            "epics=none release=none\n"
        )
    else:
        assert (
            res.stdout == "BACK_PRESSURE: status=ok awaiting=1 limit=3 tier=oss "
            "epics=zeta release=none\n"
        )

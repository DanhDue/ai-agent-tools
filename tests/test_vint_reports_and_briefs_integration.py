"""The runner's final report, the Gate 4 steps, the fast path, the Top 3 renderers and the role briefs.

Scenarios VINT-HP-09, VINT-ST-08, VINT-ST-09 and VINT-AR-05, plus the Gate 4 verifier prompt, the
proof requirement of `run_gate4` and the truncation line of both Top 3 renderers. Every repository
lives in `tmp_path`; receipts are written bound to the code tree at HEAD, so the report reads the
same fingerprint the Gate 4 binding uses.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

import vint_support as support

LIFECYCLE_SCRIPTS = (
    support.KIT_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
)
for _directory in (str(LIFECYCLE_SCRIPTS), str(support.DI_SCRIPTS)):
    if _directory not in sys.path:
        sys.path.insert(0, _directory)

import lifecycle_runner

review_mod = support.load_script_module("run_external_review")
registry_mod = support.load_script_module("verify_polyglot_registry")

RESUME_SCRIPT = support.KIT_ROOT / "scripts" / "resume_context.py"
EPIC = "demo"
TITLE = "# Executive Review Report: Epic 'demo'"
GATE4_LABEL = "- **Gate 4 Status**: "
PROOF_LABEL = "- **Negative Proof**: "
TOP3_HEADING = "## Top 3 Highest-Risk Findings (Synthesized Across All Rounds)"
REVIEW_HEADING = "## Top 3 Highest-Risk Findings (Executive Report)"
MISSING_FLAG = "HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing"
IGNORED = ".gitignore"
IGNORE_TEXT = "build/\n.worktrees/\n.devtool/state/\n.devtool/logs/\n"
CLEAN_REVIEW = (
    "# Code Review\n\n## Round 1\n\n- **Status**: completed\n- **Verdict**: PASS\n\n"
    "| # | Severity | Target | Problem | Resolution |\n|---|---|---|---|---|\n"
)
PROOF_ROWS = (
    [{"task": "t", "row": f"V{n}", "status": "PROVEN", "detail": ""} for n in (1, 2)]
    + [{"task": "t", "row": "V3", "status": "UNPROVABLE", "detail": "live"}]
    + [{"task": "t", "row": "V4", "status": "EXEMPT", "detail": "docs"}]
)
PROOF_LINE = "PASS (proven=2, not_proven=0, unprovable=1, blocked=0, exempt=1)"
FAST_ROW = ("V1", "RED", "test -f src/calc.py", "exit 1", "")
CALC_FILES = {"src/calc.py": "def add(a, b):\n    return a + b\n"}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))


def review_text(count: int) -> str:
    """A `review_results.md` whose round 1 records `count` distinct findings."""
    rows = "".join(
        f"| {n} | Important | src/mod{n}.py:{n} | problem number {n} | Open |\n"
        for n in range(1, count + 1)
    )
    return CLEAN_REVIEW.replace("PASS", "CHANGES REQUIRED") + rows


def report_repo(tmp_path: Path, findings: int = 5) -> Path:
    """A repository on `main` with one commit that records `findings` review findings."""
    return support.make_repo(
        tmp_path,
        {
            IGNORED: IGNORE_TEXT,
            "src/calc.py": CALC_FILES["src/calc.py"],
            f".devtool/epic/{EPIC}/review_results.md": review_text(findings),
        },
    )


def make_runner(root: Path) -> Any:
    config = lifecycle_runner.RunnerConfig(base_branch="main")
    return lifecycle_runner.LifecycleRunner(root=root, epic_slug=EPIC, config=config)


def write_quality_receipt(
    repo: Path, name: str, fields: Mapping[str, Any], *, tree: str | None = None
) -> Path:
    """Write `build/quality/<name>` bound to `tree`, default the code tree at HEAD."""
    bound = tree or registry_mod.compute_code_tree_fingerprint(repo)
    path = repo / "build" / "quality" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**fields, "code_tree_sha": bound}), encoding="utf-8")
    return path


def write_all_receipts(repo: Path) -> None:
    write_quality_receipt(
        repo, "gate4_receipt.json", {"status": "PASS", "gate4_complete": True}
    )
    write_quality_receipt(
        repo, "negative_proof.json", {"status": "PASS", "rows": PROOF_ROWS}
    )
    write_quality_receipt(
        repo,
        "epic_audit.json",
        {"result": "PASS", "human_read": True, "reasons": ["protected-paths-changed"]},
    )


def line_after_title(report: str) -> str:
    return next(line for line in report.splitlines()[1:] if line.strip())


def line_with(report: str, label: str) -> str:
    return next(line for line in report.splitlines() if line.startswith(label))


def test_vint_hp_09_final_report_reads_statuses_from_receipts(tmp_path: Path) -> None:
    """[VINT-HP-09] [Tier C - Integration] The final executive report reads its statuses instead of asserting them."""
    repo = report_repo(tmp_path)
    runner = make_runner(repo)
    write_all_receipts(repo)

    report = runner.render_final_executive_report()

    lines = report.splitlines()
    assert lines[0] == TITLE
    assert lines[1:4] == [
        "",
        "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed",
        "",
    ]
    assert "showing 3 of 5" in report
    assert "PASS (Candidate certified)" not in report
    assert line_with(report, GATE4_LABEL) == f"{GATE4_LABEL}PASS (gate4_complete=true)"
    assert line_with(report, PROOF_LABEL) == f"{PROOF_LABEL}{PROOF_LINE}"

    (repo / "build" / "quality" / "epic_audit.json").unlink()
    assert line_after_title(runner.render_final_executive_report()) == MISSING_FLAG

    (repo / "build" / "quality" / "gate4_receipt.json").unlink()
    gate4_line = line_with(runner.render_final_executive_report(), GATE4_LABEL)
    assert "UNKNOWN" in gate4_line


@pytest.mark.parametrize(
    ("receipt", "expected"),
    [
        (
            {
                "human_read": True,
                "reasons": ["existing-tests-amended", "out-of-scope-fix"],
            },
            "HUMAN_READ_REQUIRED: yes reasons=existing-tests-amended,out-of-scope-fix",
        ),
        ({"human_read": False, "reasons": []}, "HUMAN_READ_REQUIRED: no reasons=none"),
        ({"human_read": True, "reasons": []}, "HUMAN_READ_REQUIRED: yes reasons=none"),
        (None, MISSING_FLAG),
        ("not json {", MISSING_FLAG),
        ([1, 2], MISSING_FLAG),
        ({"human_read": "no", "reasons": "none"}, MISSING_FLAG),
        ({"reasons": []}, MISSING_FLAG),
    ],
    ids=[
        "yes-two-reasons",
        "no",
        "yes-without-reasons",
        "absent",
        "unparsable",
        "not-an-object",
        "wrong-types",
        "no-flag-field",
    ],
)
def test_vint_hp_09_flag_line_in_each_audit_state(
    tmp_path: Path, receipt: object, expected: str
) -> None:
    """[VINT-HP-09] [Tier C - Integration] The flag line comes from a current audit receipt and fails towards a human read."""
    repo = report_repo(tmp_path)
    path = repo / "build" / "quality" / "epic_audit.json"
    if isinstance(receipt, dict):
        write_quality_receipt(repo, "epic_audit.json", receipt)
    elif isinstance(receipt, list):
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(receipt), encoding="utf-8")
    elif receipt is not None:
        path.parent.mkdir(parents=True)
        path.write_text(str(receipt), encoding="utf-8")

    report = make_runner(repo).render_final_executive_report()

    assert line_after_title(report) == expected


def test_vint_hp_09_audit_receipt_of_another_code_tree_is_not_current(
    tmp_path: Path,
) -> None:
    """[VINT-HP-09] [Tier C - Integration] An audit receipt bound to another tree gives the missing-receipt flag."""
    repo = report_repo(tmp_path)
    write_quality_receipt(
        repo,
        "epic_audit.json",
        {"human_read": False, "reasons": []},
        tree="0" * 64,
    )

    report = make_runner(repo).render_final_executive_report()

    assert line_after_title(report) == MISSING_FLAG


@pytest.mark.parametrize(
    ("kind", "label", "fields", "current"),
    [
        (
            "gate4_receipt.json",
            GATE4_LABEL,
            {"status": "PASS", "gate4_complete": True},
            "PASS (gate4_complete=true)",
        ),
        (
            "gate4_receipt.json",
            GATE4_LABEL,
            {"status": "FAIL", "gate4_complete": False},
            "FAIL (gate4_complete=false)",
        ),
        (
            "gate4_receipt.json",
            GATE4_LABEL,
            {"status": "PASS"},
            "PASS (gate4_complete=false)",
        ),
        (
            "negative_proof.json",
            PROOF_LABEL,
            {"status": "PASS", "rows": PROOF_ROWS},
            PROOF_LINE,
        ),
        (
            "negative_proof.json",
            PROOF_LABEL,
            {"status": "FAIL", "rows": PROOF_ROWS[:1]},
            "FAIL (proven=1, not_proven=0, unprovable=0, blocked=0, exempt=0)",
        ),
        (
            "negative_proof.json",
            PROOF_LABEL,
            {"status": "BLOCKED", "rows": []},
            "BLOCKED (proven=0, not_proven=0, unprovable=0, blocked=0, exempt=0)",
        ),
    ],
    ids=[
        "gate4-pass",
        "gate4-fail",
        "gate4-incomplete",
        "proof-pass",
        "proof-fail",
        "proof-blocked",
    ],
)
@pytest.mark.parametrize("state", ["current", "absent", "stale", "unreadable"])
def test_vint_st_09_status_lines_in_each_receipt_state(
    tmp_path: Path,
    kind: str,
    label: str,
    fields: Mapping[str, Any],
    current: str,
    state: str,
) -> None:
    """[VINT-ST-09] [Tier C - Integration] A status line is current, absent or stale and a stale receipt never prints its status."""
    repo = report_repo(tmp_path)
    if state == "current":
        write_quality_receipt(repo, kind, fields)
    elif state == "stale":
        write_quality_receipt(repo, kind, fields, tree="f" * 64)
    elif state == "unreadable":
        target = repo / "build" / "quality" / kind
        target.parent.mkdir(parents=True)
        target.write_text("{not json", encoding="utf-8")
    expected = {
        "current": current,
        "absent": "UNKNOWN (no receipt)",
        "stale": "UNKNOWN (stale receipt)",
        "unreadable": "UNKNOWN (no receipt)",
    }[state]

    report = make_runner(repo).render_final_executive_report()

    assert line_with(report, label) == f"{label}{expected}"


def test_vint_st_09_receipt_without_a_code_tree_is_stale(tmp_path: Path) -> None:
    """[VINT-ST-09] [Tier C - Integration] A receipt that records no code tree cannot be shown as current."""
    repo = report_repo(tmp_path)
    path = repo / "build" / "quality" / "gate4_receipt.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"status": "PASS", "gate4_complete": True}))

    report = make_runner(repo).render_final_executive_report()

    assert line_with(report, GATE4_LABEL) == f"{GATE4_LABEL}UNKNOWN (stale receipt)"


@pytest.mark.parametrize(
    ("change", "stale"),
    [
        ({"src/calc.py": "def add(a, b):\n    return a - b\n"}, True),
        ({".devtool/GATE_LEDGER.md": "Gate 4 approved\n"}, False),
    ],
    ids=["production-change", "ledger-only-commit"],
)
def test_vint_st_09_final_report_does_not_repeat_a_status_from_another_code_tree(
    tmp_path: Path, change: Mapping[str, str | None], stale: bool
) -> None:
    """[VINT-ST-09] [Tier C - Integration] The final report does not repeat a status from another code tree."""
    repo = report_repo(tmp_path)
    write_all_receipts(repo)
    support.commit(repo, "[DEMO] Later commit", change)

    report = make_runner(repo).render_final_executive_report()

    gate4_line = line_with(report, GATE4_LABEL)
    proof_line = line_with(report, PROOF_LABEL)
    if stale:
        assert gate4_line == f"{GATE4_LABEL}UNKNOWN (stale receipt)"
        assert proof_line == f"{PROOF_LABEL}UNKNOWN (stale receipt)"
        assert "PASS" not in gate4_line + proof_line
        assert line_after_title(report) == MISSING_FLAG
    else:
        assert "PASS" in gate4_line
        assert "PASS" in proof_line
        assert (
            line_after_title(report)
            == "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed"
        )


@pytest.mark.parametrize("total", [0, 2, 3, 4, 5])
def test_vint_hp_09_runner_top3_table_discloses_dropped_findings(
    tmp_path: Path, total: int
) -> None:
    """[VINT-HP-09] [Tier C - Integration] The report's Top 3 table says how many findings it dropped."""
    repo = report_repo(tmp_path, findings=total)

    lines = make_runner(repo).render_final_executive_report().splitlines()

    after_heading = lines[lines.index(TOP3_HEADING) + 1]
    if total > 3:
        assert after_heading == f"showing 3 of {total} findings"
    else:
        assert not any(line.startswith("showing ") for line in lines)


@pytest.mark.parametrize("total", [0, 1, 3, 4, 7])
def test_vint_hp_09_triage_top3_section_discloses_dropped_findings(total: int) -> None:
    """[VINT-HP-09] [Tier C - Integration] The triage Top 3 section says how many findings it dropped."""
    rows = [
        [str(n), "Important", f"src/m{n}.py:{n}", f"problem {n}", ""]
        for n in range(1, total + 1)
    ]

    lines = review_mod.top_risk_findings_section(rows, limit=3)

    assert lines[0] == REVIEW_HEADING
    if total > 3:
        assert lines[1] == f"showing 3 of {total} findings"
        assert sum(line.startswith("| #") for line in lines) == 3
    else:
        assert not any(line.startswith("showing ") for line in lines)


def fast_task() -> support.FixtureTask:
    """A done task with one RED row that holds while `src/calc.py` is missing."""
    return support.FixtureTask(
        stem="task_01_calc",
        allowed=("src/calc.py",),
        rows=(FAST_ROW,),
        files=CALC_FILES,
    )


def certified_epic(tmp_path: Path, *, complete: bool) -> support.FixtureEpic:
    """A fixture epic whose worktree holds a Gate 4 receipt for HEAD, with no proof receipt."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={IGNORED: IGNORE_TEXT, "README.md": "demo\n"},
        tasks=[fast_task()],
    )
    worktree = epic.worktree
    head = support.git(worktree, "rev-parse", "HEAD")
    receipt = {
        "status": "PASS",
        "profile": "epic",
        "repository_sha": head,
        "verified_code_sha": head,
        "base_ref": epic.base,
        "base_sha": support.git(worktree, "rev-parse", epic.base),
        "merge_base_sha": support.git(worktree, "merge-base", epic.base, "HEAD"),
        "gate4_complete": complete,
    }
    write_quality_receipt(worktree, "gate4_receipt.json", receipt)
    return epic


def test_vint_st_08_fast_path_refuses_a_certified_receipt_without_proof(
    tmp_path: Path,
) -> None:
    """[VINT-ST-08] [Tier C - Integration] The runner's fast path refuses a certified receipt that has no proof."""
    epic = certified_epic(tmp_path, complete=True)
    support.commit(
        epic.worktree,
        "[DEMO] Record the review",
        {f".devtool/epic/{EPIC}/review_results.md": CLEAN_REVIEW},
    )
    receipt_path = epic.worktree / "build" / "quality" / "gate4_receipt.json"
    before = receipt_path.read_bytes()
    runner = make_runner(epic.worktree)
    assert not (epic.worktree / "build" / "quality" / "negative_proof.json").exists()

    refused, reason = runner._try_fast_path_gate4_rebind()

    assert refused is False
    assert reason.startswith("audit_epic_failed")
    assert receipt_path.read_bytes() == before

    proved = support.run_script(
        "prove_epic_tests.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
    )
    assert proved.returncode == 0, proved.stdout + proved.stderr

    rebound, detail = runner._try_fast_path_gate4_rebind()

    head = support.git(epic.worktree, "rev-parse", "HEAD")
    assert (rebound, detail) == (True, head)
    assert json.loads(receipt_path.read_text())["repository_sha"] == head


def gate4_pass_payload(worktree: Path) -> str:
    verdict = {
        "candidate_sha": support.git(worktree, "rev-parse", "HEAD"),
        "verdict": "PASS",
        "audit_exit": 0,
        "quality_check_report": "build/quality/gate4_receipt.json",
        "failures": [],
    }
    return f"```json\n{json.dumps(verdict)}\n```\n"


def test_vint_st_08_run_gate4_requires_the_proof_before_certifying(
    tmp_path: Path,
) -> None:
    """[VINT-ST-08] [Tier C - Integration] `run_gate4` certifies the receipt only when the proof receipt vouches for the tree."""
    epic = certified_epic(tmp_path, complete=False)
    runner = make_runner(epic.worktree)
    receipt_path = epic.worktree / "build" / "quality" / "gate4_receipt.json"
    stdout = gate4_pass_payload(epic.worktree)

    with (
        patch.object(runner, "sync_gate_ledger", return_value=True),
        patch.object(runner.dispatcher, "dispatch", return_value=(0, stdout, "")),
    ):
        refused, detail = runner.run_gate4()
        assert refused is False
        assert "negative_proof_missing" in detail
        assert json.loads(receipt_path.read_text())["gate4_complete"] is False

        support.write_proof_receipt(
            epic.worktree, base=epic.base, epic_dir=epic.epic_dir
        )
        certified, _ = runner.run_gate4()

    assert certified is True
    assert json.loads(receipt_path.read_text())["gate4_complete"] is True


def test_vint_se_27_run_gate4_records_the_rejection_reason_in_last_error(
    tmp_path: Path,
) -> None:
    """[SE-27] [Tier C - Integration] When every attempt is rejected, `run_gate4` records the last rejection reason in `last_error`."""
    epic = certified_epic(tmp_path, complete=False)
    runner = make_runner(epic.worktree)
    stdout = gate4_pass_payload(epic.worktree)

    with (
        patch.object(runner, "sync_gate_ledger", return_value=True),
        patch.object(runner.dispatcher, "dispatch", return_value=(0, stdout, "")),
    ):
        refused, detail = runner.run_gate4()

    assert (refused, runner.state.last_error) == (False, detail)
    assert "negative_proof_missing" in detail


def test_vint_st_08_report_mode_certifies_without_a_proof_receipt(
    tmp_path: Path,
) -> None:
    """[VINT-ST-08] [Tier C - Integration] In `report` mode `run_gate4` still certifies a receipt that has no proof."""
    epic = support.make_fixture_epic(
        tmp_path,
        base_files={IGNORED: IGNORE_TEXT, "README.md": "demo\n"},
        tasks=[fast_task()],
        registry={"verification_integrity": "report"},
    )
    worktree = epic.worktree
    head = support.git(worktree, "rev-parse", "HEAD")
    write_quality_receipt(
        worktree,
        "gate4_receipt.json",
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": head,
            "base_ref": epic.base,
            "base_sha": support.git(worktree, "rev-parse", epic.base),
            "merge_base_sha": support.git(worktree, "merge-base", epic.base, "HEAD"),
            "gate4_complete": False,
        },
    )
    runner = make_runner(worktree)

    with (
        patch.object(runner, "sync_gate_ledger", return_value=True),
        patch.object(
            runner.dispatcher,
            "dispatch",
            return_value=(0, gate4_pass_payload(worktree), ""),
        ),
    ):
        certified, _ = runner.run_gate4()

    assert certified is True


def test_vint_ar_05_gate4_prompt_runs_the_proof_before_the_audit(
    tmp_path: Path,
) -> None:
    """[VINT-AR-05] [Tier C - Integration] The Gate 4 verifier prompt proves the tests, then audits with the proof required."""
    repo = report_repo(tmp_path)

    prompt = make_runner(repo)._build_gate4_verifier_prompt(1)

    prove = prompt.index("`d3nexus prove-tests --epic-dir demo --base main`")
    audit = prompt.index("audit_epic.py --epic-dir demo --base main --require-proof`")
    assert prove < audit
    audit_lines = [line for line in prompt.splitlines() if "audit_epic.py" in line]
    assert audit_lines
    assert all(line.endswith("--require-proof`") for line in audit_lines)
    for verdict_line in ("NEGATIVE_PROOF:", "HUMAN_READ_REQUIRED:", "EPIC_AUDIT:"):
        assert verdict_line in prompt
    assert "verbatim" in prompt


@pytest.fixture
def brief_repo(tmp_path: Path) -> Path:
    parent = tmp_path / "brief"
    parent.mkdir()
    return support.make_repo(parent, {"README.md": "x\n"})


def emit_brief(repo: Path, role: str, *extra: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in support.AMBIENT_GIT}
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    env["WORKSPACE_ROOT"] = str(repo)
    return subprocess.run(
        [
            sys.executable,
            str(RESUME_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            role,
            "--epic",
            EPIC,
            *extra,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


COLD_DIFF = "Ignore any narrative of what was implemented; read the diff."
CLAIM = "Treat deviations_from_task as a claim to verify, not as a fact."


@pytest.mark.parametrize(
    ("role", "extra"),
    [
        ("task-reviewer", ()),
        ("task-reviewer", ("--review-pass", "2")),
        ("gate4-verifier", ()),
    ],
    ids=["reviewer-pass-1", "reviewer-pass-2", "gate4-verifier"],
)
def test_vint_ar_05_briefs_forbid_implementer_narrative(
    brief_repo: Path, role: str, extra: tuple[str, ...]
) -> None:
    """[VINT-AR-05] [Tier C - Integration] Reviewer and verifier briefs forbid implementer narrative."""
    done = emit_brief(brief_repo, role, *extra)

    assert done.returncode == 0, done.stderr
    assert COLD_DIFF in done.stdout
    assert CLAIM in done.stdout


def test_vint_ar_05_verifier_brief_names_the_proof_before_the_audit(
    brief_repo: Path,
) -> None:
    """[VINT-AR-05] [Tier C - Integration] The verifier brief runs the proof first and requires both verdict lines verbatim."""
    done = emit_brief(brief_repo, "gate4-verifier")

    assert done.returncode == 0, done.stderr
    text = done.stdout
    assert text.index("d3nexus prove-tests") < text.index("audit_epic.py")
    assert "`NEGATIVE_PROOF:`" in text
    assert "`EPIC_AUDIT:`" in text
    assert "verbatim" in text


@pytest.mark.parametrize(
    "tracked",
    [{"build/keep.txt": "tracked\n"}, {"build/quality/old.json": "{}\n"}],
    ids=["quality-directory-untracked", "quality-directory-tracked"],
)
def test_vint_se_24_review_dirty_check_ignores_quality_receipts(
    tmp_path: Path, tracked: dict[str, str]
) -> None:
    """[SE-24] [Tier A - Unit] The review dirty check skips untracked `build/quality/` receipts and nothing else under `build/`."""
    repo = support.make_repo(tmp_path, {IGNORED: ".worktrees/\n", **tracked})
    support.write_files(
        repo,
        {
            "build/quality/epic_audit.json": "{}\n",
            "build/stray/notes.txt": "stray\n",
        },
    )

    dirty = review_mod.status_lines(repo)

    assert not any("build/quality" in line for line in dirty)
    assert any("build/stray" in line for line in dirty)

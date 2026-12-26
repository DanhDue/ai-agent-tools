"""Task 07 of gate4_throughput: Pre-Review Gate on profile pr, one Gate 4 on profile epic."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
REVIEW_SCRIPT = IMPL_SCRIPTS / "run_external_review.py"
RUNNER_SCRIPT = LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
RECEIPT_REL = Path("build") / "quality" / "gate4_receipt.json"
PRE_REVIEW_PREFIX = "Pre-Review Gate PASS ("

for _path in (QC_SCRIPTS, IMPL_SCRIPTS, LIFECYCLE_SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.pop("PYTEST_CURRENT_TEST", None)
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD")


def _make_repo(root: Path) -> Path:
    """A repo on epic/demo off main: epic directory, task mirror and quality registry, build/ ignored."""
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "g4t@example.com")
    _git(root, "config", "user.name", "G4T Test")
    (root / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/review_config.json\nbuild/\n",
        encoding="utf-8",
    )
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    epic = root / ".devtool" / "epic" / "demo"
    epic.mkdir(parents=True)
    (epic / "demo.md").write_text("# demo\n", encoding="utf-8")
    (epic / "task_01_demo.md").write_text(
        '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n# Task 1\n', encoding="utf-8"
    )
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    (quality / "check_quality.json").write_text(
        json.dumps({"schema_version": 1, "providers": []}) + "\n", encoding="utf-8"
    )
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Base commit")
    _git(root, "checkout", "-q", "-b", "epic/demo")
    (root / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "[DEMO] Implement feature")
    return root


def _write_receipt(repo: Path, **fields: Any) -> bytes:
    path = repo / RECEIPT_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fields, indent=2) + "\n", encoding="utf-8")
    return path.read_bytes()


def test_g4t_ec_11_only_an_epic_receipt_can_be_marked_complete(tmp_path: Path) -> None:
    """[G4T-EC-11] A PASS receipt of profile pr is refused by mark_gate4_complete_on_receipt and left byte-identical."""
    vpr: Any = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    repo = _make_repo(tmp_path / "repo")
    before = _write_receipt(
        repo, status="PASS", profile="pr", repository_sha=_head(repo)
    )

    result = vpr.mark_gate4_complete_on_receipt(repo)

    assert result == {
        "status": "FAIL",
        "gate4_complete": False,
        "reason": "receipt_profile_not_epic",
    }
    assert (repo / RECEIPT_REL).read_bytes() == before


# --- G4T-ST-06 / G4T-AR-06: code review refuses a SHA without a quality receipt ---


def _fake_claude(bin_dir: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "claude"
    script.write_text(
        '#!/bin/sh\ncat >/dev/null\necho invoked >> "$G4T_MARKER"\necho "Verdict: PASS"\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bin_dir


def _review(
    repo: Path, tmp_path: Path, *extra: str
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run `run_external_review.py run` in code mode with a fake claude; return the marker path.

    Claude starts in the sandbox, so the marker lies in the cache folder of its CLI, where the rules let it write.
    """
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    marker = home / "Library" / "Caches" / "claude-cli-nodejs" / "reviewer_invoked"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.unlink(missing_ok=True)
    bin_dir = _fake_claude(tmp_path / "bin")
    env = _git_env(
        {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "G4T_MARKER": str(marker),
            "HOME": str(home),
            "REAL_HOME": str(home),
        }
    )
    proc = subprocess.run(
        [
            sys.executable,
            str(REVIEW_SCRIPT),
            "run",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--cli",
            "claude",
            *extra,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return proc, marker


def test_g4t_st_06_code_review_starts_only_on_a_sha_with_a_quality_receipt(
    tmp_path: Path,
) -> None:
    """[G4T-ST-06] Code review at round 1 entry needs a passing epic receipt bound to HEAD; later rounds are not checked."""
    repo = _make_repo(tmp_path / "repo")

    proc, marker = _review(repo, tmp_path)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "quality receipt" in proc.stderr
    assert not marker.exists()

    _write_receipt(
        repo,
        status="PASS",
        profile="pr",
        repository_sha=_git(repo, "rev-parse", "main"),
    )
    proc, marker = _review(repo, tmp_path)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "quality receipt" in proc.stderr
    assert not marker.exists()

    _write_receipt(repo, status="PASS", profile="pr", repository_sha=_head(repo))
    proc, marker = _review(repo, tmp_path)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "quality receipt" in proc.stderr
    assert not marker.exists()

    _write_receipt(repo, status="PASS", profile="epic", repository_sha=_head(repo))
    proc, marker = _review(repo, tmp_path)
    assert marker.exists(), proc.stdout + proc.stderr

    # Round 1 is now recorded as completed; commit it, then add a Fix commit with no receipt.
    assert "- **Status**: completed" in (
        repo / ".devtool" / "epic" / "demo" / "review_results.md"
    ).read_text(encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Record review round 1")
    (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Fix review findings")
    (repo / RECEIPT_REL).unlink()

    proc, marker = _review(repo, tmp_path)
    assert marker.exists(), proc.stdout + proc.stderr


def test_g4t_ar_06_no_receipt_check_keeps_standalone_reviews_possible(
    tmp_path: Path,
) -> None:
    """[G4T-AR-06] --no-receipt-check lets a code review run on a SHA without any quality receipt."""
    repo = _make_repo(tmp_path / "repo")
    assert not (repo / RECEIPT_REL).exists()

    proc, marker = _review(repo, tmp_path, "--no-receipt-check")

    assert marker.exists(), proc.stdout + proc.stderr


# --- G4T-ST-08: receipts written by a pr run ---

ARCHITECTURE_CAPABILITY = [sys.executable, "-c", "print('arch ok')"]


def _manifest(test_command: list[str]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "capabilities": {"architecture": ARCHITECTURE_CAPABILITY, "test": test_command},
        "profiles": {"pr": ["test"], "epic": ["architecture", "test"]},
    }


PASSING_MANIFEST = _manifest([sys.executable, "-c", "print('test ok')"])
FAILING_MANIFEST = _manifest([sys.executable, "-c", "raise SystemExit(1)"])


def _quality_repo(root: Path) -> Path:
    repo = _make_repo(root)
    quality = repo / ".agents" / "quality"
    (quality / "check_quality.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr", "epic"],
                    }
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    _set_manifest(repo, PASSING_MANIFEST)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Register python provider")
    return repo


def _set_manifest(repo: Path, manifest: dict[str, Any]) -> None:
    (repo / ".agents" / "quality" / "python-quality.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def _quality_run(repo: Path, profile: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            profile,
            "--execute",
            "--base-ref",
            "main",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        env=_git_env({"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"}),
    )


def _receipt(repo: Path) -> dict[str, Any]:
    return json.loads((repo / RECEIPT_REL).read_text(encoding="utf-8"))


def test_g4t_st_08_pr_run_writes_a_pr_receipt_and_never_displaces_an_epic_receipt(
    tmp_path: Path,
) -> None:
    """[G4T-ST-08] A passing pr run writes a pr receipt, never replaces an epic receipt, and a failing one removes only a pr receipt."""
    repo = _quality_repo(tmp_path / "repo")
    head = _head(repo)

    assert _quality_run(repo, "pr").returncode == 0
    receipt = _receipt(repo)
    assert receipt["status"] == "PASS"
    assert receipt["profile"] == "pr"
    assert receipt["repository_sha"] == head
    assert receipt["gate4_complete"] is False

    assert _quality_run(repo, "epic").returncode == 0
    assert _receipt(repo)["profile"] == "epic"
    epic_bytes = (repo / RECEIPT_REL).read_bytes()
    assert _quality_run(repo, "pr").returncode == 0
    assert (repo / RECEIPT_REL).read_bytes() == epic_bytes

    _set_manifest(repo, FAILING_MANIFEST)
    assert _quality_run(repo, "pr").returncode == 1
    assert (repo / RECEIPT_REL).read_bytes() == epic_bytes

    (repo / RECEIPT_REL).unlink()
    _set_manifest(repo, PASSING_MANIFEST)
    assert _quality_run(repo, "pr").returncode == 0
    assert _receipt(repo)["profile"] == "pr"
    _set_manifest(repo, FAILING_MANIFEST)
    assert _quality_run(repo, "pr").returncode == 1
    assert not (repo / RECEIPT_REL).exists()


UNDECODABLE_RECEIPT = b"\xff\xfe{\x00"


def _write_undecodable_receipt(repo: Path) -> Path:
    path = repo / RECEIPT_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(UNDECODABLE_RECEIPT)
    return path


def test_g4t_st_06_undecodable_receipt_refuses_the_review_without_a_traceback(
    tmp_path: Path,
) -> None:
    """[G4T-ST-06] A receipt that is not valid UTF-8 counts as no receipt: the review is refused with the receipt message, not a traceback."""
    repo = _make_repo(tmp_path / "repo")
    _write_undecodable_receipt(repo)

    proc, marker = _review(repo, tmp_path)

    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "quality receipt" in proc.stderr
    assert "Traceback" not in proc.stderr
    assert not marker.exists()


def test_g4t_ec_11_undecodable_receipt_is_corrupt_for_marking_and_rebinding(
    tmp_path: Path,
) -> None:
    """[G4T-EC-11] A receipt that is not valid UTF-8 is reported as corrupt by mark_gate4_complete_on_receipt and the rebind, and left byte-identical."""
    vpr: Any = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    repo = _make_repo(tmp_path / "repo")
    path = _write_undecodable_receipt(repo)

    marked = vpr.mark_gate4_complete_on_receipt(repo)
    rebound = vpr.rebind_gate4_receipt_if_code_unchanged(repo)

    assert marked["reason"] == "corrupt_receipt"
    assert marked["gate4_complete"] is False
    assert rebound["reason"] == "corrupt_receipt"
    assert rebound["rebound"] is False
    assert path.read_bytes() == UNDECODABLE_RECEIPT


def test_g4t_st_08_undecodable_receipt_never_crashes_a_pr_run(tmp_path: Path) -> None:
    """[G4T-ST-08] A passing pr run replaces a receipt that is not valid UTF-8; a failing one leaves it alone, and neither crashes."""
    repo = _quality_repo(tmp_path / "repo")
    path = _write_undecodable_receipt(repo)

    proc = _quality_run(repo, "pr")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr
    assert _receipt(repo)["profile"] == "pr"

    path.write_bytes(UNDECODABLE_RECEIPT)
    _set_manifest(repo, FAILING_MANIFEST)

    proc = _quality_run(repo, "pr")

    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr
    assert path.read_bytes() == UNDECODABLE_RECEIPT


# --- G4T-HP-11 / G4T-ST-07 / G4T-FR-06: the lifecycle runner order ---


def _runner_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    epic_verdict: str = "PASS",
) -> tuple[int, Any, dict[str, Any]]:
    """Drive LifecycleRunner.run() from the implementation stage with a recording dispatcher and review stub."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = _make_repo(tmp_path / "repo")
    lr: Any = _load_module("lifecycle_runner", RUNNER_SCRIPT)
    runner = lr.LifecycleRunner(
        root=repo, epic_slug="demo", config=lr.RunnerConfig(base_branch="main")
    )
    runner.state.active_stage = lr.StageName.IMPLEMENTATION.value
    events: list[str] = []
    briefs: list[str] = []

    def dispatch(
        persona: str, mode: str, prompt: str, *, brief_role: str = "", **_: Any
    ) -> tuple[int, str, str, bool]:
        assert brief_role == "gate4-verifier", brief_role
        gate = "pre-review" if "--critic-not-due" in prompt else "gate4"
        briefs.append(prompt)
        events.append(f"brief:{gate}")
        verdict = epic_verdict if gate == "gate4" else "PASS"
        report = {
            "candidate_sha": _head(repo),
            "verdict": verdict,
            "audit_exit": 0,
            "quality_check_report": "pass",
            "failures": [] if verdict == "PASS" else ["unit: failed"],
        }
        return 0, f"```json\n{json.dumps(report)}\n```\n", "", True

    real_save = runner.save_state

    def save_state() -> None:
        verdict = runner.state.last_verdict or ""
        if verdict.startswith(PRE_REVIEW_PREFIX):
            events.append("saved:pre-review")
        real_save()

    def sync_gate_ledger(gate_num: int, approved_text: str, by: str = "x") -> bool:
        events.append(f"ledger:{gate_num}")
        return True

    real_run = subprocess.run

    def fake_subprocess(cmd: Any, **kwargs: Any) -> Any:
        parts = [str(part) for part in cmd]
        if any("run_external_review.py" in part for part in parts):
            if "--kind" in parts and parts[parts.index("--kind") + 1] == "critic":
                return MagicMock(returncode=3, stdout="", stderr="")
            if "run" in parts:
                events.append("review")
                review = repo / ".devtool" / "epic" / "demo" / "review_results.md"
                review.write_text(
                    "# Cross-Model Review: demo\n\n## Round 1\n\n"
                    "- **Status**: completed\n- **Verdict**: PASS\n\n"
                    "| # | Severity | Location | Problem | Decision |\n"
                    "|---|----------|----------|---------|----------|\n",
                    encoding="utf-8",
                )
                return MagicMock(returncode=0, stdout="PASS\n", stderr="")
            if "triage" in parts:
                return MagicMock(
                    returncode=0,
                    stdout="## Auto-Triage Gate\n\n- **Action**: AUTO_PASS_CLEAN\n",
                    stderr="",
                )
        return real_run(cmd, **kwargs)

    with (
        patch.object(runner, "step_implementation", return_value=True),
        patch.object(runner, "_dispatch_persona", side_effect=dispatch),
        patch.object(runner, "_apply_code_fixes", return_value=False),
        patch.object(runner, "save_state", side_effect=save_state),
        patch.object(runner, "sync_gate_ledger", side_effect=sync_gate_ledger),
        patch("subprocess.run", side_effect=fake_subprocess),
    ):
        code = runner.run()
    return code, runner, {"events": events, "briefs": briefs}


def test_g4t_hp_11_runner_runs_profile_pr_before_review_and_profile_epic_once_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[G4T-HP-11] The runner issues one Pre-Review brief, then the review, then one Gate 4 brief, both on profile epic."""
    code, runner, seen = _runner_run(tmp_path, monkeypatch)

    briefs, events = seen["briefs"], seen["events"]
    assert len(briefs) == 2
    assert "--profile epic --execute" in briefs[0]
    assert "--profile epic --execute" in briefs[1]
    assert [e for e in events if e.startswith("brief:") or e == "review"] == [
        "brief:pre-review",
        "review",
        "brief:gate4",
    ]
    assert code == 0
    assert runner.state.active_stage == "awaiting_finish"


def test_g4t_st_07_pre_review_gate_is_a_state_update_and_gate_4_is_recorded_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[G4T-ST-07] The Pre-Review Gate saves a Pre-Review Gate PASS verdict before review; the ledger records gate 4 once, after the Gate 4 brief."""
    _, _, seen = _runner_run(tmp_path, monkeypatch)

    events = seen["events"]
    assert events.count("ledger:4") == 1
    assert events.index("ledger:4") > events.index("brief:gate4")
    assert "saved:pre-review" in events
    assert events.index("saved:pre-review") < events.index("review")


def test_g4t_fr_06_failing_gate_4_after_convergence_does_not_finish_the_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[G4T-FR-06] A Gate 4 brief that returns FAIL leaves run() at exit 1, short of awaiting_finish, with no gate 4 ledger entry."""
    code, runner, seen = _runner_run(tmp_path, monkeypatch, epic_verdict="FAIL")

    events = seen["events"]
    assert code == 1
    assert runner.state.active_stage != "awaiting_finish"
    assert "ledger:4" not in events
    assert [e for e in events if e.startswith("brief:") or e == "review"] == [
        "brief:pre-review",
        "review",
        "brief:gate4",
    ]


# --- G4T-AR-07: documents ---


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


SKILL_FILES = (
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-implementation/SKILL.md",
    "skills/cross-model-review/SKILL.md",
)


def test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps() -> (
    None
):
    """[G4T-AR-07] Skills and rules name the Pre-Review Gate and profile epic (decision D2 of gate_parity_round2 ends profile pr), drop Gate 4 Local PASS, and stay within their caps."""
    texts = {rel: _read(rel) for rel in (*SKILL_FILES, "rules/CRITICAL_RULES.md")}
    for rel, text in texts.items():
        assert "Pre-Review Gate" in text, rel
        assert "Gate 4 Local PASS" not in text, rel
    for rel in SKILL_FILES:
        assert "--profile epic" in texts[rel], rel

    rules = texts["rules/CRITICAL_RULES.md"]
    assert len(rules.encode("utf-8")) <= 8192
    assert len(rules.split()) <= 1000
    assert len(texts["skills/dev-lifecycle/SKILL.md"].split()) <= 2500
    assert len(texts["skills/dev-implementation/SKILL.md"].split()) <= 4500


class TestPreReviewGate_Integration:
    """Tier C1 scenarios of the Pre-Review Gate; the class name is the runner provenance the done gate reads."""

    test_g4t_ec_11_only_an_epic_receipt_can_be_marked_complete = staticmethod(
        test_g4t_ec_11_only_an_epic_receipt_can_be_marked_complete
    )
    test_g4t_st_06_code_review_starts_only_on_a_sha_with_a_quality_receipt = (
        staticmethod(
            test_g4t_st_06_code_review_starts_only_on_a_sha_with_a_quality_receipt
        )
    )
    test_g4t_ar_06_no_receipt_check_keeps_standalone_reviews_possible = staticmethod(
        test_g4t_ar_06_no_receipt_check_keeps_standalone_reviews_possible
    )
    test_g4t_st_08_pr_run_writes_a_pr_receipt_and_never_displaces_an_epic_receipt = staticmethod(
        test_g4t_st_08_pr_run_writes_a_pr_receipt_and_never_displaces_an_epic_receipt
    )
    test_g4t_st_06_undecodable_receipt_refuses_the_review_without_a_traceback = (
        staticmethod(
            test_g4t_st_06_undecodable_receipt_refuses_the_review_without_a_traceback
        )
    )
    test_g4t_ec_11_undecodable_receipt_is_corrupt_for_marking_and_rebinding = (
        staticmethod(
            test_g4t_ec_11_undecodable_receipt_is_corrupt_for_marking_and_rebinding
        )
    )
    test_g4t_st_08_undecodable_receipt_never_crashes_a_pr_run = staticmethod(
        test_g4t_st_08_undecodable_receipt_never_crashes_a_pr_run
    )
    test_g4t_hp_11_runner_runs_profile_pr_before_review_and_profile_epic_once_after = staticmethod(
        test_g4t_hp_11_runner_runs_profile_pr_before_review_and_profile_epic_once_after
    )
    test_g4t_st_07_pre_review_gate_is_a_state_update_and_gate_4_is_recorded_once = (
        staticmethod(
            test_g4t_st_07_pre_review_gate_is_a_state_update_and_gate_4_is_recorded_once
        )
    )
    test_g4t_fr_06_failing_gate_4_after_convergence_does_not_finish_the_stage = (
        staticmethod(
            test_g4t_fr_06_failing_gate_4_after_convergence_does_not_finish_the_stage
        )
    )
    test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps = (
        staticmethod(
            test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps
        )
    )

"""Tier C integration TDD suite for Full Auto decision schema and atomic FIX_LOOP pivot cap.

Covers BDD scenarios:
- DSPF-HP-02: d3nexus full-auto log-decision validates canonical ALLOWED_DECISION_STAGES, supports --stage, logs the documented JSON example, and uses post-Round-2 wording
- DSPF-EC-02: canonicalize_decision_pivot_key accepts matching explicit canonical keys for _pass1, _pass2, and _r1 symbols while blocking synthetic suffixes and epic-stage category overrides
- DSPF-ST-02: Interactive log-decision increments pivot_counts to 1 on first FIX_LOOP and fails closed exit 2 with PIVOT_EXHAUSTED_FIX_LOOP on repeat without appending FAD-02
- DSPF-AR-02: Atomic Wave-1 runner and interactive pivot canonicalization enforces a single-pivot cap across runner-to-interactive, interactive-to-runner, and concurrent calls
- DSPF-FR-02: full_auto_mode.log_decision fails closed with schema hints and ALLOWED_DECISION_STAGES when stage or decided_by_persona is missing or misspelled
"""

from __future__ import annotations

from collections.abc import Iterator
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import ModuleType
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
FULL_AUTO_PATH = SCRIPTS_DIR / "full_auto_mode.py"
LIFECYCLE_RUNNER_PATH = LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
PROTOCOL_DOC_PATH = (
    REPO_ROOT / "skills" / "full-auto-on" / "arbiter-and-queue-protocol.md"
)
FULL_AUTO_ON_SKILL_PATH = REPO_ROOT / "skills" / "full-auto-on" / "SKILL.md"
BIN_D3NEXUS = REPO_ROOT / "bin" / "d3nexus"

EXPECTED_CANONICAL_STAGES: tuple[str, ...] = (
    "stage_1",
    "design_critic",
    "gate_1",
    "stage_2",
    "principal_review",
    "gate_2",
    "gate_3",
    "implementation",
    "task_review",
    "cross_model_review",
    "gate4",
)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) == str(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod: ModuleType = importlib.util.module_from_spec(spec)
    parent = str(path.parent)
    inserted = False
    if parent not in sys.path:
        sys.path.insert(0, parent)
        inserted = True
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    finally:
        if inserted:
            try:
                sys.path.remove(parent)
            except ValueError:
                pass
    return mod


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Isolate HOME, REAL_HOME, git configs, and profile vars inside tmp_path."""
    home = tmp_path / "_isolated_home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    yield home


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"
    return res.stdout.strip()


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "dspf-test@example.invalid")
    _git(repo, "config", "user.name", "DSPF Test")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\nbuild/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# DSPF Demo Repo\n", encoding="utf-8")
    _git(repo, "add", ".gitignore", "README.md")
    _git(repo, "commit", "-q", "-m", "Initial commit")


def _run_d3nexus(
    cwd: Path,
    *args: str,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), *args],
        cwd=cwd,
        env=_clean_env(),
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )


def _arm_demo_epic(repo: Path, epic: str = "demo-epic") -> None:
    res = _run_d3nexus(
        repo,
        "full-auto",
        "on",
        "--epics",
        epic,
        "--base",
        "main",
        "--for",
        "12",
    )
    assert res.returncode == 0, f"full-auto on failed: {res.stderr}\n{res.stdout}"


def _read_ledger_lines(repo: Path, epic: str = "demo-epic") -> list[dict[str, Any]]:
    path = repo / ".devtool" / "state" / f"full_auto_decisions.{epic}.jsonl"
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_state(repo: Path) -> dict[str, Any]:
    path = repo / ".devtool" / "state" / "full_auto_mode.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _decision_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "stage": "cross_model_review",
        "round": 1,
        "trigger": "FIX_LOOP",
        "reported_location": "scripts/foo.py:40",
        "symbol": "run_sync",
        "category": "RUNTIME_SAFETY",
        "decided_by_persona": "ai_architect_reviewer",
        "decided_by_model": "gemini-4-argon-high",
        "options": [
            {
                "id": "A",
                "summary": "Retry inline loop guard",
                "tradeoffs": "Minimal diff; repeats Round 1 symptom",
            },
            {
                "id": "B",
                "summary": "Pivot to canonical lock-scoped state update",
                "tradeoffs": "Touches 2 helpers; fixes root cause",
            },
        ],
        "selected_option": "B",
        "rationale": "Option B eliminates the repeated failure class within Allowed files.",
        "contract_gap_note": None,
    }
    base.update(overrides)
    return base


def _extract_documented_log_decision_json(doc_text: str) -> str:
    """Return the worked log-decision JSON example block from arbiter-and-queue-protocol.md."""
    blocks = re.findall(r"```json\s*\n(.*?)\n```", doc_text, flags=re.DOTALL)
    for block in blocks:
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and "decided_by_persona" in parsed:
            return block
    raise AssertionError(
        "No worked log-decision JSON example containing 'decided_by_persona' "
        f"found in {PROTOCOL_DOC_PATH}"
    )


def test_dspf_hp_02_canonical_stages_cli_flag_and_protocol_example(
    tmp_path: Path,
) -> None:
    """[DSPF-HP-02] [Tier C - Integration] d3nexus full-auto log-decision validates canonical ALLOWED_DECISION_STAGES, supports --stage, logs the documented JSON example, and uses post-Round-2 wording."""
    fam = _load_module("full_auto_mode", FULL_AUTO_PATH)
    assert getattr(fam, "ALLOWED_DECISION_STAGES", None) == EXPECTED_CANONICAL_STAGES

    repo = tmp_path / "repo_hp02"
    _init_git_repo(repo)
    _arm_demo_epic(repo, "demo-epic")

    protocol_text = PROTOCOL_DOC_PATH.read_text(encoding="utf-8")
    worked_json_str = _extract_documented_log_decision_json(protocol_text)

    # 1. Execute documented JSON example with --stage principal_review
    res_1 = _run_d3nexus(
        repo,
        "full-auto",
        "log-decision",
        "--epic",
        "demo-epic",
        "--stage",
        "principal_review",
        stdin_text=worked_json_str,
    )
    assert res_1.returncode == 0, f"log-decision #1 failed: {res_1.stderr}"
    rec_1 = json.loads(res_1.stdout)
    assert rec_1["decision_id"] == "FAD-01"
    assert rec_1["stage"] == "principal_review"
    assert rec_1["decided_by_persona"] == "ai_architect_reviewer"

    # 2. Second call passes "stage": "gate_4" in JSON -> normalized to "gate4"
    payload_2 = json.loads(worked_json_str)
    payload_2["stage"] = "gate_4"
    res_2 = _run_d3nexus(
        repo,
        "full-auto",
        "log-decision",
        "--epic",
        "demo-epic",
        stdin_text=json.dumps(payload_2),
    )
    assert res_2.returncode == 0, f"log-decision #2 failed: {res_2.stderr}"
    rec_2 = json.loads(res_2.stdout)
    assert rec_2["decision_id"] == "FAD-02"
    assert rec_2["stage"] == "gate4"

    # 3. Omitting "stage" from JSON while passing --stage stage_2 populates stage cleanly
    payload_3 = json.loads(worked_json_str)
    payload_3.pop("stage", None)
    res_3 = _run_d3nexus(
        repo,
        "full-auto",
        "log-decision",
        "--epic",
        "demo-epic",
        "--stage",
        "stage_2",
        stdin_text=json.dumps(payload_3),
    )
    assert res_3.returncode == 0, f"log-decision #3 failed: {res_3.stderr}"
    rec_3 = json.loads(res_3.stdout)
    assert rec_3["decision_id"] == "FAD-03"
    assert rec_3["stage"] == "stage_2"

    # 4. Verify post-Round-2 wording and zero residual post-Round-3 occurrences
    extra_doc = fam.consume_arbiter_extra_round.__doc__ or ""
    assert "post-Round-2" in extra_doc
    assert "post-Round-3" not in extra_doc

    assert "post-Round-2" in protocol_text or "Post-Round-2" in protocol_text
    assert "post-Round-3" not in protocol_text
    assert "Post-Round-3" not in protocol_text

    runner_text = LIFECYCLE_RUNNER_PATH.read_text(encoding="utf-8")
    assert "post-Round-2" in runner_text
    assert "post-Round-3" not in runner_text

    skill_text = FULL_AUTO_ON_SKILL_PATH.read_text(encoding="utf-8")
    assert "--stage" in skill_text
    assert "arbiter-and-queue-protocol.md" in skill_text


def test_dspf_ec_02_canonicalize_pivot_key_authentic_symbols_vs_synthetic_and_overrides(
    tmp_path: Path,
) -> None:
    """[DSPF-EC-02] [Tier C - Integration] canonicalize_decision_pivot_key accepts matching explicit canonical keys for _pass1, _pass2, and _r1 symbols while blocking synthetic suffixes and epic-stage category overrides."""
    fam = _load_module("full_auto_mode", FULL_AUTO_PATH)
    repo = tmp_path / "repo_ec02"
    _init_git_repo(repo)
    _arm_demo_epic(repo, "demo-epic")

    # (a) Authentic symbols ending in _pass1, _pass2, _r1 (with matching explicit pivot_key) succeed
    authentic_cases = [
        (
            "scripts/manage_worker_pool.py:2243",
            "run_fix_pass1",
            None,
            "scripts/manage_worker_pool.py::run_fix_pass1",
        ),
        (
            "scripts/triage_pass2.py:18",
            "triage_pass2",
            "scripts/triage_pass2.py::triage_pass2",
            "scripts/triage_pass2.py::triage_pass2",
        ),
        (
            "scripts/parser.py:12",
            "parse_r1",
            "scripts/parser.py::parse_r1",
            "scripts/parser.py::parse_r1",
        ),
    ]
    for loc, sym, explicit_pk, expected_pk in authentic_cases:
        payload = _decision_payload(
            trigger="FIX_LOOP",
            reported_location=loc,
            symbol=sym,
            pivot_key=explicit_pk,
        )
        rec = fam.log_decision(repo, "demo-epic", payload)
        assert rec["pivot_key"] == expected_pk

    # Task-scoped empty-location decision allows canonical task IDs and default epic key
    task_scoped_ok = fam.log_decision(
        repo,
        "demo-epic",
        _decision_payload(
            stage="task_review",
            trigger="DEBATABLE_TRADEOFF",
            reported_location="",
            symbol=None,
            category=None,
            pivot_key="task_review:task_02_full_auto_safety",
        ),
    )
    assert task_scoped_ok["pivot_key"] == "task_review:task_02_full_auto_safety"

    task_scoped_default = fam.canonicalize_decision_pivot_key(
        "demo-epic",
        "implementation",
        trigger="DEBATABLE_TRADEOFF",
        reported_location="",
    )
    assert task_scoped_default == "implementation:demo-epic"

    task_scoped_matching_epic = fam.canonicalize_decision_pivot_key(
        "demo-epic",
        "task_review",
        trigger="DEBATABLE_TRADEOFF",
        reported_location="",
        explicit_pivot="task_review:demo-epic",
    )
    assert task_scoped_matching_epic == "task_review:demo-epic"

    with pytest.raises(ValueError, match="FIX_LOOP"):
        fam.canonicalize_decision_pivot_key(
            "demo-epic",
            "gate_4",
            trigger="FIX_LOOP",
            reported_location="scripts/foo.py:10",
            symbol=None,
            category=None,
        )

    epic_scoped_matching_explicit = fam.canonicalize_decision_pivot_key(
        "demo-epic",
        "principal_review",
        trigger="DEBATABLE_TRADEOFF",
        reported_location="",
        explicit_pivot="principal_review:demo-epic",
    )
    assert epic_scoped_matching_explicit == "principal_review:demo-epic"

    ledger_before = _read_ledger_lines(repo, "demo-epic")
    assert len(ledger_before) == 4

    # (b) Synthetic round suffixes and structural/category overrides MUST fail closed
    rejected_payloads: list[dict[str, Any]] = [
        # Synthetic round suffix on empty-location epic-stage pivot_key
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="",
            symbol=None,
            category="RUNTIME_SAFETY",
            pivot_key="cross_model_review:demo-epic:round2",
        ),
        # Synthetic :r2 suffix on explicit structural pivot_key
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py:2243",
            symbol="run_fix_pass1",
            pivot_key="scripts/manage_worker_pool.py::run_fix_pass1:r2",
        ),
        # Synthetic _round2 suffix on explicit structural pivot_key
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py:2243",
            symbol="run_fix_pass1",
            pivot_key="scripts/manage_worker_pool.py::run_fix_pass1_round2",
        ),
        # Colon-delimited synthetic suffix on symbol
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py:2243",
            symbol="run_fix_pass1:round2",
            pivot_key=None,
        ),
        # Colon/slash synthetic suffix on reported_location
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py:round2",
            symbol="run_fix_pass1",
            pivot_key=None,
        ),
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py/pass2",
            symbol="run_fix_pass1",
            pivot_key=None,
        ),
        # Colon-delimited synthetic suffix on embedded #symbol anchor
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py#run_fix_pass1:r2",
            symbol=None,
            category=None,
            pivot_key=None,
        ),
        # Colon-delimited synthetic suffix on category
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/manage_worker_pool.py:2243",
            symbol=None,
            category="RUNTIME_SAFETY:attempt2",
            pivot_key=None,
        ),
        # Structural override on empty-location epic-stage decision
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="",
            symbol=None,
            category="CAT_A",
            pivot_key="scripts/foo.py::bar",
        ),
        # Category suffix override on empty-location epic-stage decision
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="",
            symbol=None,
            category="CAT_A",
            pivot_key="cross_model_review:demo-epic::CAT_A",
        ),
        # Non-matching explicit structural override on non-empty location
        _decision_payload(
            stage="cross_model_review",
            trigger="DEBATABLE_TRADEOFF",
            reported_location="scripts/a.py:10",
            symbol="fn_a",
            pivot_key="scripts/b.py::fn_b",
        ),
        # Round-suffixed task ID on task-scoped stage
        _decision_payload(
            stage="implementation",
            trigger="DEBATABLE_TRADEOFF",
            reported_location="",
            symbol=None,
            category=None,
            pivot_key="implementation:task_02_round2",
        ),
        # Non-task target ID on task-scoped stage
        _decision_payload(
            stage="implementation",
            trigger="DEBATABLE_TRADEOFF",
            reported_location="",
            symbol=None,
            category=None,
            pivot_key="implementation:arbitrary_target",
        ),
        # Non-string pivot_key
        _decision_payload(
            stage="cross_model_review",
            trigger="DEBATABLE_TRADEOFF",
            reported_location="scripts/a.py:10",
            symbol="fn_a",
            pivot_key=12345,
        ),
    ]

    for bad_payload in rejected_payloads:
        with pytest.raises(ValueError):
            fam.log_decision(repo, "demo-epic", bad_payload)

        cli_res = _run_d3nexus(
            repo,
            "full-auto",
            "log-decision",
            "--epic",
            "demo-epic",
            stdin_text=json.dumps(bad_payload),
        )
        assert cli_res.returncode != 0, (
            f"Expected CLI rejection for payload={bad_payload!r}, got stdout={cli_res.stdout!r}"
        )

    assert len(_read_ledger_lines(repo, "demo-epic")) == len(ledger_before)


def test_dspf_st_02_interactive_log_decision_atomic_pivot_cap_exit_2(
    tmp_path: Path,
) -> None:
    """[DSPF-ST-02] [Tier C - Integration] Interactive log-decision increments pivot_counts to 1 on first FIX_LOOP and fails closed exit 2 with PIVOT_EXHAUSTED_FIX_LOOP on repeat without appending FAD-02."""
    repo = tmp_path / "repo_st02"
    _init_git_repo(repo)
    _arm_demo_epic(repo, "demo-epic")

    first_payload = _decision_payload(
        stage="cross_model_review",
        trigger="FIX_LOOP",
        reported_location="scripts/foo.py:40",
        symbol="run_sync",
    )
    first_res = _run_d3nexus(
        repo,
        "full-auto",
        "log-decision",
        "--epic",
        "demo-epic",
        stdin_text=json.dumps(first_payload),
    )
    assert first_res.returncode == 0, f"first FIX_LOOP failed: {first_res.stderr}"
    rec_1 = json.loads(first_res.stdout)
    assert rec_1["decision_id"] == "FAD-01"
    assert rec_1["pivot_key"] == "scripts/foo.py::run_sync"

    state_after_first = _read_state(repo)
    assert state_after_first["pivot_counts"]["scripts/foo.py::run_sync"] == 1

    # Second call for the same function at a line-shifted location must fail closed exit 2
    second_payload = _decision_payload(
        stage="cross_model_review",
        trigger="FIX_LOOP",
        reported_location="scripts/foo.py:78",
        symbol="run_sync",
    )
    second_res = _run_d3nexus(
        repo,
        "full-auto",
        "log-decision",
        "--epic",
        "demo-epic",
        stdin_text=json.dumps(second_payload),
    )
    assert second_res.returncode == 2
    assert "PIVOT_EXHAUSTED_FIX_LOOP" in second_res.stderr

    state_after_second = _read_state(repo)
    assert state_after_second["pivot_counts"]["scripts/foo.py::run_sync"] == 1

    ledger_lines = _read_ledger_lines(repo, "demo-epic")
    assert len(ledger_lines) == 1
    assert ledger_lines[0]["decision_id"] == "FAD-01"


def test_dspf_ar_02_runner_interactive_and_concurrent_single_pivot_cap(
    tmp_path: Path,
) -> None:
    """[DSPF-AR-02] [Tier C - Integration] Atomic Wave-1 runner and interactive pivot canonicalization enforces a single-pivot cap across runner-to-interactive, interactive-to-runner, and concurrent calls."""
    fam = _load_module("full_auto_mode", FULL_AUTO_PATH)
    lifecycle_runner = _load_module("lifecycle_runner", LIFECYCLE_RUNNER_PATH)

    # (a) Runner record_pivot_attempt + log_decision(enforce_pivot_cap=False) -> interactive log_decision
    repo_a = tmp_path / "repo_ar02_a"
    _init_git_repo(repo_a)
    _arm_demo_epic(repo_a, "demo-epic")

    bar_payload = _decision_payload(
        stage="cross_model_review",
        trigger="FIX_LOOP",
        reported_location="scripts/bar.py:19",
        symbol="parse",
    )
    assert fam.record_pivot_attempt(repo_a, "scripts/bar.py::parse") == (True, 1)
    runner_rec = fam.log_decision(
        repo_a, "demo-epic", bar_payload, enforce_pivot_cap=False
    )
    assert runner_rec["decision_id"] == "FAD-01"
    assert _read_state(repo_a)["pivot_counts"]["scripts/bar.py::parse"] == 1

    with pytest.raises(fam.PivotExhaustedError, match="PIVOT_EXHAUSTED_FIX_LOOP"):
        fam.log_decision(repo_a, "demo-epic", bar_payload)

    ledger_a = _read_ledger_lines(repo_a, "demo-epic")
    assert len(ledger_a) == 1
    assert ledger_a[0]["decision_id"] == "FAD-01"

    # (b) Empty-location epic-stage FIX_LOOP: interactive (CAT_A) -> runner (CAT_B)
    repo_b = tmp_path / "repo_ar02_b"
    _init_git_repo(repo_b)
    epic_dir_b = repo_b / ".devtool" / "epic" / "demo-epic"
    epic_dir_b.mkdir(parents=True, exist_ok=True)
    (epic_dir_b / "demo-epic.md").write_text(
        "# HLD\n\n- **Status**: In Progress\n- **Depends on epic**: none\n",
        encoding="utf-8",
    )
    _git(repo_b, "add", ".devtool/epic")
    _git(repo_b, "commit", "-q", "-m", "[DEMO-EPIC] Seed HLD")
    _arm_demo_epic(repo_b, "demo-epic")

    interactive_empty_loc = _decision_payload(
        stage="cross_model_review",
        trigger="FIX_LOOP",
        reported_location="",
        symbol=None,
        category="CAT_A",
    )
    rec_b = fam.log_decision(repo_b, "demo-epic", interactive_empty_loc)
    assert rec_b["decision_id"] == "FAD-01"
    assert rec_b["pivot_key"] == "cross_model_review:demo-epic"
    assert _read_state(repo_b)["pivot_counts"]["cross_model_review:demo-epic"] == 1

    runner_pkey = fam.canonicalize_decision_pivot_key(
        "demo-epic",
        "cross_model_review",
        trigger="FIX_LOOP",
        reported_location="",
        symbol=None,
        category="CAT_B",
    )
    assert runner_pkey == "cross_model_review:demo-epic"
    assert fam.record_pivot_attempt(repo_b, runner_pkey) == (False, 1)

    # Also verify lifecycle_runner._draft_fix_plan directly halts on varying category CAT_B
    runner = lifecycle_runner.LifecycleRunner(root=repo_b, epic_slug="demo-epic")
    arbiter_reply = {
        "round": 2,
        "status": "PLANNED",
        "halt_criteria": [],
        "autonomous_decisions": [
            {
                "trigger": "FIX_LOOP",
                "reported_location": "",
                "symbol": None,
                "category": "CAT_B",
                "options": interactive_empty_loc["options"],
                "selected_option": "B",
                "rationale": "Varying category should still map to cross_model_review:demo-epic.",
                "contract_gap_note": None,
            }
        ],
        "plan_markdown": "# Fix Plan Round 2\n\n- Should halt before apply.\n",
    }
    with patch.object(
        runner,
        "_dispatch_persona",
        return_value=(0, f"```json\n{json.dumps(arbiter_reply)}\n```\n", "", True),
    ):
        plan_status, criteria, detail = runner._draft_fix_plan(
            round_num=2,
            triage_stdout="CIRCUIT_BREAKER_HALT (FIX_LOOP)",
            stage_name="cross_model_review",
            full_auto_arbiter=True,
            circuit_breaker_trigger="FIX_LOOP",
        )
    assert plan_status == "HALTED"
    assert criteria == ["PIVOT_EXHAUSTED_FIX_LOOP"]
    assert "cross_model_review:demo-epic" in detail

    # (c) Concurrent interactive CLI calls on identical FIX_LOOP pivot_key allow strictly 1
    repo_c = tmp_path / "repo_ar02_c"
    _init_git_repo(repo_c)
    _arm_demo_epic(repo_c, "demo-epic")

    concurrent_payload = json.dumps(
        _decision_payload(
            stage="cross_model_review",
            trigger="FIX_LOOP",
            reported_location="scripts/concurrent.py:55",
            symbol="apply_patch",
        )
    )
    procs: list[subprocess.Popen[str]] = []
    for _ in range(4):
        proc = subprocess.Popen(
            [
                sys.executable,
                str(BIN_D3NEXUS),
                "full-auto",
                "log-decision",
                "--epic",
                "demo-epic",
            ],
            cwd=repo_c,
            env=_clean_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert proc.stdin is not None
        proc.stdin.write(concurrent_payload)
        proc.stdin.close()
        procs.append(proc)

    results = [(*proc.communicate(timeout=30), proc.returncode) for proc in procs]
    exit_codes = [rc for _, _, rc in results]
    assert exit_codes.count(0) == 1
    assert exit_codes.count(2) == 3
    for _out, err, rc in results:
        if rc == 2:
            assert "PIVOT_EXHAUSTED_FIX_LOOP" in err

    assert (
        _read_state(repo_c)["pivot_counts"]["scripts/concurrent.py::apply_patch"] == 1
    )
    ledger_c = _read_ledger_lines(repo_c, "demo-epic")
    assert len(ledger_c) == 1
    assert ledger_c[0]["decision_id"] == "FAD-01"


def test_dspf_fr_02_log_decision_fails_closed_with_schema_hints(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DSPF-FR-02] [Tier C - Integration] full_auto_mode.log_decision fails closed with schema hints and ALLOWED_DECISION_STAGES when stage or decided_by_persona is missing or misspelled."""
    fam = _load_module("full_auto_mode", FULL_AUTO_PATH)
    repo = tmp_path / "repo_fr02"
    _init_git_repo(repo)
    _arm_demo_epic(repo, "demo-epic")

    # (a) omitted stage and no --stage
    omitted_stage = _decision_payload(trigger="DEBATABLE_TRADEOFF")
    omitted_stage.pop("stage", None)

    # (b) misspelled stage='principal-review'
    misspelled_stage = _decision_payload(
        stage="principal-review", trigger="DEBATABLE_TRADEOFF"
    )

    # (c) omitted decided_by_persona
    omitted_persona = _decision_payload(trigger="DEBATABLE_TRADEOFF")
    omitted_persona.pop("decided_by_persona", None)

    for label, payload in (
        ("omitted_stage", omitted_stage),
        ("misspelled_stage", misspelled_stage),
        ("omitted_persona", omitted_persona),
    ):
        res = _run_d3nexus(
            repo,
            "full-auto",
            "log-decision",
            "--epic",
            "demo-epic",
            stdin_text=json.dumps(payload),
        )
        assert res.returncode != 0, f"{label} unexpectedly exited 0"
        assert "Required keys:" in res.stderr, (
            f"{label} missing 'Required keys:' in stderr: {res.stderr!r}"
        )
        for stage_name in EXPECTED_CANONICAL_STAGES:
            assert stage_name in res.stderr, (
                f"{label} missing canonical stage {stage_name!r} in stderr: {res.stderr!r}"
            )

    assert _read_ledger_lines(repo, "demo-epic") == []

    # Exercise all remaining validation branches & in-process cmd_log_decision error paths
    normalized_inproc = fam._validate_and_normalize_decision_payload(
        "demo-epic",
        _decision_payload(stage="gate_4", round="2", trigger="DEBATABLE_TRADEOFF"),
        commit_sha="cafebabe",
    )
    assert normalized_inproc["stage"] == "gate4"
    assert normalized_inproc["round"] == 2
    assert normalized_inproc["applied_commit_sha"] == "cafebabe"

    error_payloads: list[tuple[type[Exception], Any]] = [
        (TypeError, ["not", "a", "mapping"]),
        (ValueError, _decision_payload(decided_by_persona="orchestrator")),
        (ValueError, _decision_payload(options="bad-options")),
        (
            TypeError,
            _decision_payload(options=["not-an-obj", {"id": "B", "summary": "b"}]),
        ),
        (
            ValueError,
            _decision_payload(
                options=[
                    {"id": "", "summary": "missing id"},
                    {"id": "B", "summary": "valid"},
                ]
            ),
        ),
        (ValueError, _decision_payload(selected_option="   ")),
        (ValueError, _decision_payload(selected_option="Z")),
        (ValueError, _decision_payload(rationale="   ")),
        (
            ValueError,
            _decision_payload(
                trigger="FIX_LOOP",
                reported_location="scripts/x.py:5",
                symbol=None,
                category=None,
            ),
        ),
        (ValueError, _decision_payload(round="not-an-int")),
        (TypeError, _decision_payload(round=True)),
    ]
    for exc_type, bad_obj in error_payloads:
        with pytest.raises(exc_type) as exc_info:
            fam._validate_and_normalize_decision_payload("demo-epic", bad_obj)
        msg = str(exc_info.value)
        assert "Required keys:" in msg
        for stage_name in EXPECTED_CANONICAL_STAGES:
            assert stage_name in msg

    # Verify in-process cmd_log_decision handles file payload, --stage, applied_commit_sha, and PivotExhaustedError
    ok_file = tmp_path / "ok_decision.json"
    ok_payload = _decision_payload(
        trigger="FIX_LOOP",
        reported_location="scripts/inproc.py:10",
        symbol="run_inproc",
        applied_commit_sha="deadbeef",
        contract_gap_note="GAP-01: note",
    )
    ok_payload.pop("stage", None)
    ok_file.write_text(json.dumps(ok_payload), encoding="utf-8")

    rc_ok = fam.main(
        [
            "log-decision",
            "--root",
            str(repo),
            "--epic",
            "demo-epic",
            "--stage",
            "principal_review",
            "--from-json",
            str(ok_file),
        ]
    )
    assert rc_ok == 0
    logged_ok = json.loads(capsys.readouterr().out)
    assert logged_ok["decision_id"] == "FAD-01"
    assert logged_ok["stage"] == "principal_review"
    assert logged_ok["applied_commit_sha"] == "deadbeef"
    assert logged_ok["contract_gap_note"] == "GAP-01: note"

    # Repeat same FIX_LOOP in-process -> exit 2 with PIVOT_EXHAUSTED_FIX_LOOP
    rc_dup = fam.main(
        [
            "log-decision",
            "--root",
            str(repo),
            "--epic",
            "demo-epic",
            "--stage",
            "principal_review",
            "--from-json",
            str(ok_file),
        ]
    )
    assert rc_dup == 2
    assert "PIVOT_EXHAUSTED_FIX_LOOP" in capsys.readouterr().err

    # Invalid --stage via CLI -> exit 2 with schema hint
    rc_bad_stage = fam.main(
        [
            "log-decision",
            "--root",
            str(repo),
            "--epic",
            "demo-epic",
            "--stage",
            "principal-review",
            "--from-json",
            str(ok_file),
        ]
    )
    assert rc_bad_stage == 2
    bad_stage_err = capsys.readouterr().err
    assert "Required keys:" in bad_stage_err
    assert "principal_review" in bad_stage_err

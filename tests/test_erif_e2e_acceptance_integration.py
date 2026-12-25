"""Tier C end-to-end integration tests for ERIF Task 05: ad-hoc artifacts, prompts, parser, env Needs, and Section 53.

Covers BDD scenarios:
- ERIF-HP-06: Standalone --doc and ad-hoc code reviews persist both .raw.log and full Phase A + Phase B triage .md under build/reviews/.
- ERIF-HP-07: --developer-note threads across all 5 review entry points and agy prompts and --effort respect plan-mode and model suffixes.
- ERIF-EC-06: FINDING_UNBRACKETED parses unbracketed Severity path:locator em-dash lines without matching generic prose bullets.
- ERIF-ST-04: collect_facts constructs effective_env with kit_env, discloses redacted DB/port vars, and honors kit_env-populated task Needs.
- ERIF-AR-04: scripts/verify.sh Section 53 registers all 5 ERIF suites and review/implementation SKILL.md docs stay under word caps and pass check_document.py.
- ERIF-FR-04: collect_facts raises two-arg PreconditionFailedError before spawning pytest when a required non-C2 task Verification Needs variable is unset in effective_env.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
import contextlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from types import ModuleType
from typing import Any
from unittest import mock

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
CHECK_DOCUMENT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

if str(REVIEW_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(REVIEW_SCRIPTS_DIR))

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_module(
    "run_external_review", REVIEW_SCRIPTS_DIR / "run_external_review.py"
)


@pytest.fixture(autouse=True)
def _reset_rer_overrides() -> Any:
    yield
    for attr in (
        "_pool_override",
        "_quota_fetcher_override",
        "_launcher_override",
        "_preflight_override",
        "_binary_resolver_override",
        "_resident_probe_override",
    ):
        if hasattr(rer, attr):
            setattr(rer, attr, None)


def _active_quota_stub(_cli: str, _profile: str | None = None) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "five_hour": {"fraction": 0.90},
        "seven_day": {"fraction": 0.90},
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
        "argonWeekly": {"fraction": 0.90},
    }


def _hermetic_env(
    home_dir: Path,
    bin_dir: Path | None = None,
    extra: Mapping[str, str] | None = None,
    *,
    drop: tuple[str, ...] = (),
) -> dict[str, str]:
    drop_set = set(_AMBIENT_GIT_VARS) | set(drop)
    base = {k: v for k, v in os.environ.items() if k not in drop_set}
    path_val = (
        f"{bin_dir}{os.pathsep}{base.get('PATH', '')}"
        if bin_dir is not None
        else base.get("PATH", "")
    )
    env = {
        **base,
        "PATH": path_val,
        "HOME": str(home_dir),
        "REAL_HOME": str(home_dir),
        "AGY_PROFILE": "",
        "ANTIGRAVITY_PROFILE": "",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "ERIF Test",
        "GIT_AUTHOR_EMAIL": "erif@example.com",
        "GIT_COMMITTER_NAME": "ERIF Test",
        "GIT_COMMITTER_EMAIL": "erif@example.com",
    }
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _install_bin(bin_dir: Path, name: str, script: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / name
    target.write_text(script, encoding="utf-8")
    target.chmod(0o755)
    return target


def _run_rer_in_process(
    cwd: Path,
    home_dir: Path,
    argv: list[str],
    *,
    bin_dir: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    drop_env: tuple[str, ...] = (),
) -> tuple[int, str, str]:
    env = _hermetic_env(home_dir, bin_dir=bin_dir, extra=extra_env, drop=drop_env)
    out_buf, err_buf = io.StringIO(), io.StringIO()
    old_cwd = Path.cwd()
    os.chdir(cwd)
    try:
        with (
            mock.patch.dict(os.environ, env, clear=True),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            try:
                rc = int(rer.main(argv))
            except SystemExit as exc:
                rc = int(exc.code) if isinstance(exc.code, int) else 1
    finally:
        os.chdir(old_cwd)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _init_repo_with_commits(
    tmp_path: Path, name: str = "repo"
) -> tuple[Path, Path, dict[str, str], str]:
    repo = tmp_path / name
    home = tmp_path / f"{name}_home"
    repo.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    env = _hermetic_env(home)
    _git(repo, env, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text("build/\n.worktrees/\n", encoding="utf-8")
    (repo / "README.md").write_text("# Sample Repo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock() -> bool:\n    return True\n", encoding="utf-8"
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Initial commit")
    base_sha = _git(repo, env, "rev-parse", "HEAD")
    return repo, home, env, base_sha


def _write_ready_epic_repo(
    tmp_path: Path,
    *,
    epic_slug: str = "demo_epic",
    hld_integration_line: str = "Integration results: true -> build/demo.xml",
    task_verification_rows: str | None = None,
    include_integration_roots: bool = True,
    task_status: str = "todo",
) -> tuple[Path, Path, dict[str, str], str]:
    repo, home, env, base_sha = _init_repo_with_commits(tmp_path, f"{epic_slug}_repo")
    epic_dir = repo / ".devtool" / "epic" / epic_slug
    features_dir = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    (epic_dir / f"2026-12-17-{epic_slug}-design.md").write_text(
        "# Demo Design Spec\n\n"
        "## Table of Contents\n\n"
        "- [Goal](#goal)\n"
        "- [Acceptance](#acceptance)\n\n"
        "## Goal\n\n"
        "Keep lock ordering deterministic.\n\n"
        "## Acceptance\n\n"
        "Lock ordering succeeds deterministically.\n",
        encoding="utf-8",
    )
    roots_line = "Integration test roots: tests\n" if include_integration_roots else ""
    (epic_dir / f"{epic_slug}.md").write_text(
        "# Demo High-Level Design\n\n"
        "## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Impact Analysis](#impact-analysis)\n"
        "- [Shared Contract Impact](#shared-contract-impact)\n"
        "- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        "- **Design model**: `qwen2.5-coder:32b`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Deterministic lock order\n\n"
        "- **Assumption**: `acquire_lock` returns True.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "### LCD-2: Positive retry bound\n\n"
        "- **Assumption**: Retries are bounded.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "### LCD-3: Stdlib implementation\n\n"
        "- **Assumption**: Stdlib suffices for `src/lock.py`.\n"
        "- **If wrong**: Import failure surfaces immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "## Impact Analysis\n\n"
        "| File | Change |\n"
        "| --- | --- |\n"
        "| `src/lock.py` | Update `acquire_lock` |\n\n"
        "## Shared Contract Impact\n\n"
        "None.\n\n"
        "## Integration Test Plan and Boundary Matrix\n\n"
        f"{roots_line}"
        "Protected paths: README.md\n"
        f"{hld_integration_line}\n\n"
        "## Verification Environment\n\n"
        "- **Data Isolation**: tmp_path only; documents `D3NEXUS_KIT`, `SIMULATOR_UDID`, `TEST_DATABASE_URL`.\n"
        "- **Forbidden Live Stores**: None.\n\n"
        "## Comprehensive BDD Scenario Coverage\n\n"
        "Covers `DEMO-HP-01` in [bdd_scenarios.md](bdd_scenarios.md).\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "1. [Task 01](task_01_sample.md) — Update `acquire_lock` (`DEMO-HP-01`).\n",
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD Scenarios: Demo\n\n"
        "## Table of Contents\n\n"
        "- [Happy Path](#happy-path)\n\n"
        "## Happy Path\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n",
        encoding="utf-8",
    )
    if task_verification_rows is None:
        task_verification_rows = (
            "| V1 | RED | `false` | exit 1 | — |\n"
            "| V2 | GREEN | `true` | exit 0 | — |\n"
            "| V3 | TIER-B | `ruff check src/lock.py tests/test_demo_integration.py && mypy src/lock.py tests/test_demo_integration.py` | exit 0 | — |\n"
            "| V4 | TIER-C | `true` | exit 0; results build/demo.xml | — |\n"
        )
    task_body = (
        "---\n"
        'id: "task_01_sample"\n'
        f'status: "{task_status}"\n'
        'priority: "high"\n'
        "assignee: null\n"
        f'epic: "{epic_slug}"\n'
        "dueDate: null\n"
        'created: "2026-12-17T10:00:00+07:00"\n'
        'modified: "2026-12-17T10:00:00+07:00"\n'
        "completedAt: null\n"
        'labels: ["lock"]\n'
        'order: "a01"\n'
        'review_tier: "full"\n'
        "---\n\n"
        "# Task 01: Sample Lock Ordering\n\n"
        f"Epic: [{epic_slug}]({epic_slug}.md)\n\n"
        "## Requirement Analysis\n\n"
        "Keep `acquire_lock` deterministic while honoring `LCD-1`, `LCD-2`, and `LCD-3`.\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `src/lock.py`\n"
        "- `tests/test_demo_integration.py`\n\n"
        "Read-only context:\n"
        "- `README.md`\n\n"
        "## Design Rationale & Applicable Skills\n\n"
        "- Apply `d3nexus:test-driven-development`.\n\n"
        "## Impact Analysis & Blast Radius\n\n"
        "- **Target Files & Symbols**:\n"
        "  - `src/lock.py`: `acquire_lock`\n"
        "- **Downstream Callers**: none.\n"
        "- **Cross-Platform Bridges**: none.\n"
        "- **Target Coverage Threshold**: >= 90%.\n\n"
        "### BDD SCENARIOS\n\n"
        "Covers: DEMO-HP-01\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n"
        f"{task_verification_rows}\n"
        "## Stop and Report If\n\n"
        "- A symbol or path does not match.\n\n"
        "## Decisions Already Made\n\n"
        "- `src/lock.py` returns True.\n\n"
        "## Definition of Done\n\n"
        "- [x] `acquire_lock` verified (V2, V3, V4) — exit 0\n\n"
        "## Dependencies & Blockers\n\n"
        "- None.\n\n"
        "## References & Rollback\n\n"
        f"- Reference HLD: [{epic_slug}.md]({epic_slug}.md)\n"
    )
    (epic_dir / "task_01_sample.md").write_text(task_body, encoding="utf-8")
    (features_dir / "task_01_sample.md").write_text(
        task_body.replace(
            f"]({epic_slug}.md)", f"](../epic/{epic_slug}/{epic_slug}.md)"
        ),
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_demo_integration.py").write_text(
        '"""Covers DEMO-HP-01."""\ndef test_demo_hp_01() -> None:\n    assert True\n',
        encoding="utf-8",
    )
    (repo / "docs").mkdir(parents=True, exist_ok=True)
    (repo / "docs" / "rfc.md").write_text(
        "# Lock Ordering RFC\n\n## Overview\n\nCanonical lock hierarchy.\n",
        encoding="utf-8",
    )
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock() -> bool:\n    # ordered lock acquisition\n    return True\n",
        encoding="utf-8",
    )
    (repo / "build").mkdir(parents=True, exist_ok=True)
    (repo / "build" / "demo.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1">'
        '<testcase name="test_demo_hp_01" classname="tests.test_demo_integration"/>'
        "</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Add demo_epic and lock update")
    return repo, home, env, base_sha


def _start_fake_ollama_server(
    captured_payloads: list[dict[str, Any]],
    reply_text: str = (
        "Position: approve\n"
        "Strongest-Objection: none\n"
        "Top-3-Risks:\n"
        "1. none\n"
        "Verdict: PASS\n"
    ),
) -> tuple[HTTPServer, str, threading.Thread]:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            body = json.dumps({"version": "0.9.0"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            if self.path == "/api/show":
                body = json.dumps({"parameters": "num_ctx 32768"}).encode("utf-8")
            else:
                captured_payloads.append(payload)
                body = (
                    json.dumps(
                        {
                            "message": {"role": "assistant", "content": reply_text},
                            "done": True,
                            "done_reason": "stop",
                        }
                    ).encode("utf-8")
                    + b"\n"
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}", thread


# ---------------------------------------------------------------------------
# ERIF-HP-06: Ad-hoc & --doc artifact persistence under build/reviews/
# ---------------------------------------------------------------------------


def test_erif_hp_06_doc_and_adhoc_reviews_persist_raw_log_and_triage_markdown(
    tmp_path: Path,
) -> None:
    """[ERIF-HP-06] [Tier C - Integration] Standalone --doc and ad-hoc code reviews persist both .raw.log and full Phase A + Phase B triage .md under build/reviews/."""
    repo, home, env, _base_sha = _init_repo_with_commits(tmp_path, "adhoc_repo")
    docs_dir = repo / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "rfc_sample.md").write_text(
        "# Sample RFC\n\n## Overview\n\nInitial proposal text.\n",
        encoding="utf-8",
    )
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock() -> bool:\n    return True  # updated\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Add standalone RFC and code delta")
    head_sha = _git(repo, env, "rev-parse", "HEAD")

    bin_dir = tmp_path / "fake_bin"
    fake_codex = """#!/usr/bin/env python3
import sys
_ = sys.stdin.read()
sys.stdout.write(
    "Phase A analysis: reviewed RFC and diff.\\n"
    "Position: concerns\\n"
    "Strongest-Objection: Wording in overview is slightly ambiguous.\\n"
    "Top-3-Risks:\\n"
    "1. Ambiguous wording could mislead implementers.\\n"
    "Verdict: PASS\\n"
    "[Minor] docs/rfc_sample.md:2 — tighten wording. Proposed: clarify\\n"
)
sys.stderr.write("codex diagnostic line\\n")
"""
    _install_bin(bin_dir, "codex", fake_codex)
    rer._quota_fetcher_override = _active_quota_stub

    # 1. Standalone --doc review (run twice to verify invocation-unique non-overwriting persistence)
    rc_doc_1, out_doc_1, err_doc_1 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--doc",
            "docs/rfc_sample.md",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
        ],
        bin_dir=bin_dir,
    )
    assert rc_doc_1 == 0, err_doc_1
    rc_doc_2, out_doc_2, err_doc_2 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--doc",
            "docs/rfc_sample.md",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
        ],
        bin_dir=bin_dir,
    )
    assert rc_doc_2 == 0, err_doc_2

    # 2. Ad-hoc code review
    rc_code, out_code, err_code = _run_rer_in_process(
        repo,
        home,
        ["run", "--base", "HEAD^", "--cli", "codex"],
        bin_dir=bin_dir,
    )
    assert rc_code == 0, err_code

    saved_raw_paths: list[Path] = []
    saved_md_paths: list[Path] = []
    for label, stdout_text, expected_kind in (
        ("doc-1", out_doc_1, "principal"),
        ("doc-2", out_doc_2, "principal"),
        ("adhoc-code", out_code, "code"),
    ):
        assert "Review Triage" in stdout_text, label
        assert "Position:" in stdout_text, label
        assert "Strongest-Objection:" in stdout_text, label
        assert "Top-3-Risks:" in stdout_text, label
        assert "docs/rfc_sample.md:2" in stdout_text, label
        raw_m = re.search(
            r"^Saved raw review log:\s*(build/reviews/\S+\.raw\.log)\s*$",
            stdout_text,
            re.MULTILINE,
        )
        md_m = re.search(
            r"^Saved triage report:\s*(build/reviews/\S+\.md)\s*$",
            stdout_text,
            re.MULTILINE,
        )
        assert raw_m is not None, (
            f"{label} missing Saved raw review log footer:\n{stdout_text}"
        )
        assert md_m is not None, (
            f"{label} missing Saved triage report footer:\n{stdout_text}"
        )

        raw_rel = raw_m.group(1)
        md_rel = md_m.group(1)
        assert f"_{expected_kind}_adhoc_{head_sha[:7]}_" in raw_rel
        assert f"_{expected_kind}_adhoc_{head_sha[:7]}_" in md_rel
        assert raw_rel.removesuffix(".raw.log") == md_rel.removesuffix(".md")

        raw_file = repo / raw_rel
        md_file = repo / md_rel
        assert raw_file.is_file(), f"Missing {raw_file}"
        assert md_file.is_file(), f"Missing {md_file}"
        saved_raw_paths.append(raw_file)
        saved_md_paths.append(md_file)

        raw_content = raw_file.read_text(encoding="utf-8")
        assert "Phase A analysis: reviewed RFC and diff." in raw_content
        assert "codex diagnostic line" in raw_content

        md_content = md_file.read_text(encoding="utf-8")
        assert "Position:" in md_content
        assert "concerns" in md_content
        assert "Strongest-Objection:" in md_content
        assert "Wording in overview is slightly ambiguous." in md_content
        assert "Top-3-Risks:" in md_content
        assert "## Findings" in md_content
        assert "| # | Severity | Location | Problem |" in md_content
        assert "docs/rfc_sample.md:2" in md_content
        assert "tighten wording" in md_content

    # Repeated runs on the same SHA must persist distinct files without overwriting earlier ones
    assert len(set(saved_raw_paths)) == 3
    assert len(set(saved_md_paths)) == 3

    # Zero epic review files created in repo root or .devtool/epic/
    assert not (repo / "principal_review.md").exists()
    assert not (repo / "review_results.md").exists()
    assert list(repo.glob(".devtool/epic/**/principal_review.md")) == []
    assert list(repo.glob(".devtool/epic/**/review_results.md")) == []


# ---------------------------------------------------------------------------
# ERIF-HP-07: --developer-note across 5 modes & agy plan-mode / --effort
# ---------------------------------------------------------------------------


def test_erif_hp_07_developer_note_all_5_modes_and_agy_plan_mode_effort_hygiene(
    tmp_path: Path,
) -> None:
    """[ERIF-HP-07] [Tier C - Integration] --developer-note threads across all 5 review entry points and agy prompts and --effort respect plan-mode and model suffixes."""
    repo, home, env, _base_sha = _write_ready_epic_repo(
        tmp_path,
        epic_slug="demo_epic",
        hld_integration_line=(
            'Integration results: python3 -c "import pathlib; '
            "p = pathlib.Path('build/demo.xml'); p.parent.mkdir(parents=True, exist_ok=True); "
            'p.write_text(\'<testsuite><testcase name=\\"test_demo_hp_01\\" '
            'classname=\\"tests.test_demo_integration\\"/></testsuite>\')" '
            "-> build/demo.xml"
        ),
        task_status="todo",
    )
    head_sha = _git(repo, env, "rev-parse", "HEAD")

    # Configure quality manifest + passing pr receipt bound to HEAD
    (repo / ".agents" / "quality").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "quality" / "check_quality.json").write_text(
        json.dumps({"schema_version": 1, "providers": []}), encoding="utf-8"
    )
    (repo / "build" / "quality").mkdir(parents=True, exist_ok=True)
    _git(repo, env, "add", ".agents/quality/check_quality.json")
    _git(repo, env, "commit", "-q", "-m", "Add quality manifest")
    head_sha = _git(repo, env, "rev-parse", "HEAD")
    (repo / "build" / "quality" / "gate4_receipt.json").write_text(
        json.dumps(
            {
                "status": "PASS",
                "profile": "epic",
                "repository_sha": head_sha,
            }
        ),
        encoding="utf-8",
    )

    capture_dir = tmp_path / "captured"
    capture_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / "fake_bin"

    fake_cli_template = """#!/usr/bin/env python3
import json, os, pathlib, sys
prompt = sys.stdin.read()
cap_dir = pathlib.Path(os.environ["ERIF_CAPTURE_DIR"])
tag = os.environ["ERIF_CAPTURE_TAG"]
(cap_dir / f"{tag}.prompt.txt").write_text(prompt, encoding="utf-8")
(cap_dir / f"{tag}.argv.json").write_text(json.dumps(sys.argv), encoding="utf-8")
sys.stdout.write(
    "Position: approve\\n"
    "Strongest-Objection: none\\n"
    "Top-3-Risks:\\n"
    "1. none\\n"
    "Verdict: PASS\\n"
)
"""
    _install_bin(bin_dir, "codex", fake_cli_template)
    _install_bin(bin_dir, "agy", fake_cli_template)
    rer._quota_fetcher_override = _active_quota_stub

    note_text = "Focus on lock ordering"

    # Mode 1: --kind principal --epic-dir
    rc1, _o1, e1 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
            "--developer-note",
            note_text,
        ],
        bin_dir=bin_dir,
        extra_env={"ERIF_CAPTURE_DIR": str(capture_dir), "ERIF_CAPTURE_TAG": "m1_pr"},
    )
    assert rc1 == 0, e1
    # Commit principal_review.md so repo stays clean for subsequent modes
    _git(repo, env, "add", ".devtool/epic/demo_epic/principal_review.md")
    _git(repo, env, "commit", "-q", "-m", "Record principal review")
    head_sha = _git(repo, env, "rev-parse", "HEAD")
    (repo / "build" / "quality" / "gate4_receipt.json").write_text(
        json.dumps({"status": "PASS", "profile": "epic", "repository_sha": head_sha}),
        encoding="utf-8",
    )

    # Mode 2: --kind principal --doc
    rc2, _o2, e2 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--doc",
            "docs/rfc.md",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
            "--developer-note",
            note_text,
        ],
        bin_dir=bin_dir,
        extra_env={"ERIF_CAPTURE_DIR": str(capture_dir), "ERIF_CAPTURE_TAG": "m2_doc"},
    )
    assert rc2 == 0, e2

    # Mode 3: --epic-dir (code review)
    rc3, _o3, e3 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD~2",
            "--cli",
            "codex",
            "--developer-note",
            note_text,
        ],
        bin_dir=bin_dir,
        extra_env={"ERIF_CAPTURE_DIR": str(capture_dir), "ERIF_CAPTURE_TAG": "m3_code"},
    )
    assert rc3 == 0, e3
    _git(repo, env, "add", ".devtool/epic/demo_epic/review_results.md")
    _git(repo, env, "commit", "-q", "-m", "Record code review")
    head_sha = _git(repo, env, "rev-parse", "HEAD")
    (repo / "build" / "quality" / "gate4_receipt.json").write_text(
        json.dumps({"status": "PASS", "profile": "epic", "repository_sha": head_sha}),
        encoding="utf-8",
    )

    # Mode 4: ad-hoc --base HEAD^ (also verify agy provider receives plan-mode guidance)
    rc4, _o4, e4 = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--base",
            "HEAD~3",
            "--cli",
            "agy",
            "--model",
            "gemini-3.1-pro",
            "--thinking-level",
            "high",
            "--developer-note",
            note_text,
        ],
        bin_dir=bin_dir,
        extra_env={
            "ERIF_CAPTURE_DIR": str(capture_dir),
            "ERIF_CAPTURE_TAG": "m4_adhoc_agy",
        },
    )
    assert rc4 == 0, e4

    # Mode 5: --cli ollama (epic run_local + ad-hoc run_local)
    ollama_payloads: list[dict[str, Any]] = []
    server, ollama_host, _thread = _start_fake_ollama_server(ollama_payloads)
    try:
        rc5, _o5, e5 = _run_rer_in_process(
            repo,
            home,
            [
                "run",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD~3",
                "--cli",
                "ollama",
                "--model",
                "qwen2.5-coder:32b",
                "--host",
                ollama_host,
                "--developer-note",
                note_text,
            ],
            bin_dir=bin_dir,
        )
        assert rc5 == 0, e5

        # Ad-hoc ollama persists build/reviews/*_adhoc_*.{raw.log,md} and carries developer note
        _git(repo, env, "add", ".devtool/epic/demo_epic/review_results.md")
        _git(repo, env, "commit", "-q", "-m", "Record ollama review")
        rc5_adhoc, o5_adhoc, e5_adhoc = _run_rer_in_process(
            repo,
            home,
            [
                "run",
                "--base",
                "HEAD~4",
                "--cli",
                "ollama",
                "--model",
                "qwen2.5-coder:32b",
                "--host",
                ollama_host,
                "--developer-note",
                note_text,
            ],
            bin_dir=bin_dir,
        )
        assert rc5_adhoc == 0, e5_adhoc
        assert "Saved triage report: build/reviews/" in o5_adhoc
    finally:
        server.shutdown()
        server.server_close()

    # Assert all 5 modes received "## Developer Special Instructions" + note_text exactly once
    for tag in ("m1_pr", "m2_doc", "m3_code", "m4_adhoc_agy"):
        prompt_text = (capture_dir / f"{tag}.prompt.txt").read_text(encoding="utf-8")
        assert "## Developer Special Instructions" in prompt_text, tag
        assert note_text in prompt_text, tag
        assert prompt_text.count("## Developer Special Instructions") == 1, tag

    assert len(ollama_payloads) >= 2
    for payload in ollama_payloads:
        user_msgs = [
            m["content"] for m in payload.get("messages", []) if m.get("role") == "user"
        ]
        assert user_msgs
        assert "## Developer Special Instructions" in user_msgs[-1]
        assert note_text in user_msgs[-1]

    # Verify _append_developer_note helper idempotency & blank handling
    base_p = "Prompt body"
    once = rer._append_developer_note(base_p, f"  {note_text}  ")
    assert once.endswith(f"\n\n## Developer Special Instructions\n\n{note_text}\n")
    assert rer._append_developer_note(once, note_text) == once
    assert rer._append_developer_note(base_p, "   ") == base_p
    assert rer._append_developer_note(base_p, None) == base_p

    # Verify both prompt templates preserve exact heading & plan-mode static guidance
    for template_path in (
        REPO_ROOT
        / "skills"
        / "dev-implementation"
        / "references"
        / "external-review-prompt.md",
        REPO_ROOT
        / "skills"
        / "principal-review"
        / "references"
        / "principal-review-prompt.md",
    ):
        text = template_path.read_text(encoding="utf-8")
        assert "\n## Mandatory Dynamic Probing Rule\n" in text
        assert "agy --sandbox --mode plan" in text
        assert "static file" in text.lower()
        assert "instead of running shell commands" in text.lower()

    # Verify agy ad-hoc invocation captured plan-mode guidance and --effort high for gemini-3.1-pro
    agy_prompt = (capture_dir / "m4_adhoc_agy.prompt.txt").read_text(encoding="utf-8")
    assert "agy --sandbox --mode plan" in agy_prompt
    agy_argv = json.loads(
        (capture_dir / "m4_adhoc_agy.argv.json").read_text(encoding="utf-8")
    )
    assert "--effort" in agy_argv
    assert agy_argv[agy_argv.index("--effort") + 1] == "high"

    # Verify _render_diff_payload mirrors agy plan-mode note for both small and truncated diffs
    small_agy = rer._render_diff_payload(
        "src/lock.py | 2 +-",
        "diff --git a/src/lock.py b/src/lock.py\n@@ -1 +1 @@\n-a\n+b",
        "main...HEAD",
        "(none)",
        provider="agy",
    )
    assert "agy --sandbox --mode plan" in small_agy
    large_agy = rer._render_diff_payload(
        "src/lock.py | 200 +-",
        "diff --git a/src/lock.py b/src/lock.py\n@@ -1,5 +1,5 @@\n" + "+x\n" * 40,
        "main...HEAD",
        "(none)",
        max_lines=5,
        provider="agy",
    )
    assert "agy --sandbox --mode plan" in large_agy
    assert "instead of running shell commands" in large_agy.lower()


@pytest.mark.parametrize(
    ("model_name", "thinking", "expected_effort"),
    [
        ("gemini-4-argon-high", "high", None),
        ("gemini-4-hydrogen-xhigh", "xhigh", None),
        ("gemini-4-flash-medium", "medium", None),
        ("gemini-4-lite-low", "low", None),
        ("gemini-4-lite-light", "light", None),
        ("gemini-4-pro-extra-high", "high", None),
        ("gemini-3.1-pro", "high", "high"),
        ("gemini-3.1-pro", "extra-high", "xhigh"),
        ("gemini-3.1-pro", "none", None),
        ("gemini-3.1-pro", None, None),
    ],
)
def test_erif_hp_07_agy_cli_command_and_via_ag_run_effort_rules(
    tmp_path: Path,
    model_name: str,
    thinking: str | None,
    expected_effort: str | None,
) -> None:
    """[ERIF-HP-07] cli_command('agy') and via_ag_run append --effort only when thinking != none and model has no effort suffix."""
    cmd = rer.cli_command("agy", model_name, thinking)
    assert cmd[:6] == ["agy", "--sandbox", "--mode", "plan", "--model", model_name]
    if expected_effort is None:
        assert "--effort" not in cmd
    else:
        assert cmd[cmd.index("--effort") + 1] == expected_effort

    captured_cmds: list[list[str]] = []

    def _fake_launcher(launch_cmd: list[str], **_kwargs: Any) -> tuple[int, str, str]:
        captured_cmds.append(list(launch_cmd))
        return 0, "Verdict: PASS\n", ""

    rer._preflight_override = lambda: True
    rer._launcher_override = _fake_launcher
    code, _out, _err, skip_reason = rer._execute_candidate(
        provider="agy",
        profile="p1",
        model_id=model_name,
        thinking_level=thinking or "none",
        via_ag_run=True,
        owner_id=None,
        pool_mod=None,
        pool_cfg=None,
        real_home=tmp_path,
        root=tmp_path,
        timeout=10,
        prompt="hello",
    )
    assert skip_reason is None
    assert code == 0
    assert len(captured_cmds) == 1
    ag_cmd = captured_cmds[0]
    if expected_effort is None:
        assert "--effort" not in ag_cmd
    else:
        assert ag_cmd[ag_cmd.index("--effort") + 1] == expected_effort


# ---------------------------------------------------------------------------
# ERIF-EC-06: FINDING_UNBRACKETED & delta_round_context format reminder
# ---------------------------------------------------------------------------


def test_erif_ec_06_finding_unbracketed_and_delta_format_reminder(
    tmp_path: Path,
) -> None:
    """[ERIF-EC-06] [Tier C - Integration] FINDING_UNBRACKETED parses unbracketed Severity path:locator em-dash lines without matching generic prose bullets."""
    defect_out = (
        "Phase A analysis complete.\n"
        "```markdown\n"
        "Critical scripts/fenced_ignored.py:12 — Example inside code fence. Proposed: ignore\n"
        "```\n"
        "Position: concerns\n"
        "Strongest-Objection: Missing lock release.\n"
        "Top-3-Risks:\n"
        "1. Lock leak on exception.\n"
        "Verdict: CHANGES REQUIRED\n"
        "Important task_04.md:Requirement Analysis §1 — Stale reference to task_03. Proposed: update link\n"
        "- Critical scripts/foo.py:42 – Missing lock release. Proposed: wrap in finally\n"
        "- Minor bin/d3nexus:10 — Missing subcommand help. Proposed: add help text\n"
        "- Important context: this is good documentation\n"
    )
    findings = rer.parse_findings(defect_out, "CHANGES REQUIRED")
    assert findings == [
        (
            "Important",
            "task_04.md:Requirement Analysis §1",
            "Stale reference to task_03. Proposed: update link",
        ),
        (
            "Critical",
            "scripts/foo.py:42",
            "Missing lock release. Proposed: wrap in finally",
        ),
        (
            "Minor",
            "bin/d3nexus:10",
            "Missing subcommand help. Proposed: add help text",
        ),
    ]

    prose_only = "Verdict: PASS\n- Important context: this is good documentation\n"
    assert rer.parse_findings(prose_only, "PASS") == []

    # Verify delta_round_context ends with the 3-line finding/verdict syntax reminder
    repo, _home, env, _base_sha = _write_ready_epic_repo(tmp_path, epic_slug="delta_ep")
    r1_sha = _git(repo, env, "rev-parse", "HEAD")
    pr_file = repo / ".devtool" / "epic" / "delta_ep" / "principal_review.md"
    pr_file.write_text(
        "# Principal Review: delta_ep\n\n"
        "## Round 1\n\n"
        f"- **SHA**: {r1_sha}\n"
        "- **Base**: main\n"
        "- **CLI**: claude\n"
        "- **Model**: opus\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | `task_01_sample.md:10` | Stale link | fixed in abc1234 |\n",
        encoding="utf-8",
    )
    task_file = repo / ".devtool" / "epic" / "delta_ep" / "task_01_sample.md"
    task_file.write_text(
        task_file.read_text(encoding="utf-8") + "\n<!-- revised -->\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Round 1 revision")
    r2_sha = _git(repo, env, "rev-parse", "HEAD")

    args = type(
        "Args",
        (),
        {
            "epic_dir": "delta_ep",
            "full": False,
            "cli": "codex",
            "model": "gpt-6.1-sol",
            "diff_limit": 1500,
        },
    )()
    block, scope_meta = rer.delta_round_context(
        repo, args, r2_sha, kind="principal", cli="codex", model="gpt-6.1-sol"
    )
    assert scope_meta["Scope"].startswith("delta from round 1")
    trailing = [ln for ln in block.strip().splitlines()[-3:]]
    assert len(trailing) == 3
    joined_tail = "\n".join(trailing)
    assert "Verdict: PASS | CHANGES REQUIRED" in joined_tail
    assert (
        "[Critical|Important|Minor] <file>:<line> — <problem>. Proposed: <fix>"
        in joined_tail
    )


# ---------------------------------------------------------------------------
# ERIF-ST-04: collect_facts effective_env, redacted DB/port disclosure & kit_env Needs
# ---------------------------------------------------------------------------


def test_erif_st_04_collect_facts_effective_env_disclosure_and_kit_env_needs(
    tmp_path: Path,
) -> None:
    """[ERIF-ST-04] [Tier C - Integration] collect_facts constructs effective_env with kit_env, discloses redacted DB/port vars, and honors kit_env-populated task Needs."""
    hld_cmd = (
        'Integration results: python3 -c "import os, pathlib; '
        "p = pathlib.Path('build/out.xml'); p.parent.mkdir(parents=True, exist_ok=True); "
        "p.write_text(os.environ['D3NEXUS_KIT'])\" -> build/out.xml"
    )
    task_rows = (
        "| V1 | RED | `python3 -c 'import sys; sys.exit(1)'` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 -c 'import os; assert os.environ[\"D3NEXUS_KIT\"]'` | exit 0 | D3NEXUS_KIT |\n"
        "| V3 | TIER-C | `python3 -c 'print(1)' # tier: C2` | exit 0; results build/c2.xml | SIMULATOR_UDID |\n"
    )
    repo, home, _env, base_sha = _write_ready_epic_repo(
        tmp_path,
        epic_slug="env_epic",
        hld_integration_line=hld_cmd,
        task_verification_rows=task_rows,
        include_integration_roots=False,
        task_status="todo",
    )
    hld_text = (repo / ".devtool" / "epic" / "env_epic" / "env_epic.md").read_text(
        encoding="utf-8"
    )

    test_env = _hermetic_env(
        home,
        extra={
            "DATABASE_URL": "postgres://user:secret@localhost:5432/app",
            "PORT": "5432",
        },
        drop=("D3NEXUS_KIT", "SIMULATOR_UDID"),
    )
    err_buf = io.StringIO()
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, test_env, clear=True),
            contextlib.redirect_stderr(err_buf),
        ):
            audit_out, results_out = rer.collect_facts(
                repo, "env_epic", base_sha, hld_text, 30
            )
    finally:
        os.chdir(old_cwd)

    assert "PASS: audit_epic.py" in audit_out
    assert "PASS:" in results_out
    out_xml = repo / "build" / "out.xml"
    assert out_xml.is_file()
    written_kit = out_xml.read_text(encoding="utf-8").strip()
    assert written_kit and Path(written_kit).is_dir()

    stderr_text = err_buf.getvalue()
    assert "info: [Pre-check env] effective:" in stderr_text
    assert "DATABASE_URL=<set>" in stderr_text
    assert "PORT=5432" in stderr_text
    assert "secret" not in stderr_text


# ---------------------------------------------------------------------------
# ERIF-FR-04: collect_facts raises PreconditionFailedError before spawning pytest
# ---------------------------------------------------------------------------


def test_erif_fr_04_collect_facts_raises_precondition_error_on_missing_task_needs(
    tmp_path: Path,
) -> None:
    """[ERIF-FR-04] [Tier C - Integration] collect_facts raises two-arg PreconditionFailedError before spawning pytest when a required non-C2 task Verification Needs variable is unset in effective_env."""
    hld_cmd = (
        'Integration results: python3 -c "import pathlib; '
        "p = pathlib.Path('build/ran.marker'); p.parent.mkdir(parents=True, exist_ok=True); "
        "p.write_text('1')\" -> build/out.xml"
    )
    task_rows = (
        "| V1 | RED | `python3 -c 'import sys; sys.exit(1)'` | exit 1 | — |\n"
        "| V2 | TIER-C | `python3 -c 'print(1)'` | exit 0; results build/out.xml | TEST_DATABASE_URL |\n"
    )
    repo, home, env, base_sha = _write_ready_epic_repo(
        tmp_path,
        epic_slug="demo_epic",
        hld_integration_line=hld_cmd,
        task_verification_rows=task_rows,
        include_integration_roots=False,
        task_status="todo",
    )
    # Rename task file to match Gherkin task_01_db.md cleanly
    old_task = repo / ".devtool" / "epic" / "demo_epic" / "task_01_sample.md"
    db_task = repo / ".devtool" / "epic" / "demo_epic" / "task_01_db.md"
    old_task.rename(db_task)
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Use task_01_db.md with TEST_DATABASE_URL")

    hld_text = (repo / ".devtool" / "epic" / "demo_epic" / "demo_epic.md").read_text(
        encoding="utf-8"
    )
    test_env = _hermetic_env(home, drop=("TEST_DATABASE_URL",))

    # 1. Direct collect_facts() check
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, test_env, clear=True),
            pytest.raises(rer.PreconditionFailedError) as exc_info,
        ):
            rer.collect_facts(repo, "demo_epic", base_sha, hld_text, 30)
    finally:
        os.chdir(old_cwd)

    assert exc_info.value.gate == "Task Verification Needs"
    assert "TEST_DATABASE_URL" in exc_info.value.reason
    assert not (repo / "build" / "ran.marker").exists()

    # 2. Full CLI check returns exit code 2 and never creates build/ran.marker
    bin_dir = tmp_path / "fake_bin"
    _install_bin(bin_dir, "codex", "#!/usr/bin/env python3\nprint('Verdict: PASS')\n")
    rer._quota_fetcher_override = _active_quota_stub
    rc, _out, err = _run_rer_in_process(
        repo,
        home,
        [
            "run",
            "--epic-dir",
            "demo_epic",
            "--base",
            base_sha,
            "--cli",
            "codex",
            "--no-receipt-check",
        ],
        bin_dir=bin_dir,
        drop_env=("TEST_DATABASE_URL",),
    )
    assert rc == 2
    assert "Task Verification Needs" in err
    assert "TEST_DATABASE_URL" in err
    assert not (repo / "build" / "ran.marker").exists()


# ---------------------------------------------------------------------------
# ERIF-AR-04: verify.sh Section 53 registration & SKILL.md / markdown hygiene
# ---------------------------------------------------------------------------


def _parse_verify_sh_suites() -> list[tuple[str, str, str, int, bool]]:
    verify_text = (REPO_ROOT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    match = re.search(r"SUITES\s*=\s*(\[.*?\n\])", verify_text, flags=re.DOTALL)
    assert match is not None, "Could not locate SUITES list in scripts/verify.sh"
    parsed = ast.literal_eval(match.group(1))
    assert isinstance(parsed, list)
    return [tuple(item) for item in parsed]


def test_erif_ar_04_verify_sh_section_53_and_skill_docs_hygiene() -> None:
    """[ERIF-AR-04] [Tier C - Integration] scripts/verify.sh Section 53 registers all 5 ERIF suites and review/implementation SKILL.md docs stay under word caps and pass check_document.py."""
    suites = _parse_verify_sh_suites()
    sec53 = {
        path: (sec, mode, prio, smoke)
        for sec, mode, path, prio, smoke in suites
        if sec == "53"
    }
    expected_erif = {
        "tests/test_erif_worktree_and_bookkeeping_integration.py": (
            "53",
            "pytest",
            20,
            False,
        ),
        "tests/test_erif_oauth_and_quota_preflight_integration.py": (
            "53",
            "pytest",
            20,
            False,
        ),
        "tests/test_erif_runner_isolation_and_preflight_integration.py": (
            "53",
            "pytest",
            25,
            False,
        ),
        "tests/test_erif_scope_and_revision_integration.py": (
            "53",
            "pytest",
            20,
            False,
        ),
        "tests/test_erif_e2e_acceptance_integration.py": ("53", "pytest", 20, True),
    }
    for suite_path, expected_tuple in expected_erif.items():
        assert suite_path in sec53, f"Section 53 missing {suite_path}"
        assert sec53[suite_path] == expected_tuple
        assert (REPO_ROOT / suite_path).is_file(), (
            f"Registered suite missing: {suite_path}"
        )
    # Existing OOM guardrail suite must remain intact
    assert "tests/test_cross_repo_oom_guardrails.py" in sec53

    # SKILL.md word-count cap and operational notes
    impl_skill = (REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    impl_words = len(impl_skill.split())
    assert impl_words <= 4500, (
        f"skills/dev-implementation/SKILL.md exceeded 4500 words: {impl_words}"
    )
    assert impl_words <= 4470, (
        f"skills/dev-implementation/SKILL.md exceeded 4470 target cap: {impl_words}"
    )
    for token in ("review_worktree", "--new-revision", "resets=", "effective_env"):
        assert token in impl_skill, f"dev-implementation/SKILL.md missing {token!r}"

    pr_skill = (REPO_ROOT / "skills" / "principal-review" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    for token in ("review_worktree", "--new-revision", "build/reviews/", "resets="):
        assert token in pr_skill, f"principal-review/SKILL.md missing {token!r}"

    cmr_skill = (REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    for token in (
        "review_worktree",
        "--new-revision",
        "build/reviews/",
        "effective_env",
        "resets=",
    ):
        assert token in cmr_skill, f"cross-model-review/SKILL.md missing {token!r}"

    # All 5 modified markdown docs pass check_document.py with 0 findings
    doc_targets = [
        "skills/dev-implementation/references/external-review-prompt.md",
        "skills/principal-review/references/principal-review-prompt.md",
        "skills/principal-review/SKILL.md",
        "skills/cross-model-review/SKILL.md",
        "skills/dev-implementation/SKILL.md",
    ]
    clean_env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    doc_proc = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT_SCRIPT), *doc_targets],
        cwd=REPO_ROOT,
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc_proc.returncode == 0, doc_proc.stdout + doc_proc.stderr

    # scripts/verify.sh --static-only --quiet exits 0
    verify_env = {**clean_env, "VERIFY_SH_ACTIVE": "1"}
    verify_proc = subprocess.run(
        ["bash", str(REPO_ROOT / "scripts" / "verify.sh"), "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=verify_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert verify_proc.returncode == 0, verify_proc.stdout + verify_proc.stderr


# ---------------------------------------------------------------------------
# Round 1 Regressions: Stale integration report rejection & local ad-hoc classifier
# ---------------------------------------------------------------------------


def test_collect_facts_rejects_stale_source_and_untracked_reports(
    tmp_path: Path,
) -> None:
    """collect_facts prefers snapshot reports, rejects stale/explicit-output source_root fallbacks, and rejects stale untracked snapshot reports."""
    repo, home, env, base_sha = _write_ready_epic_repo(
        tmp_path,
        epic_slug="stale_rpt_epic",
        hld_integration_line="Integration results: true -> build/demo.xml",
        include_integration_roots=True,
        task_status="todo",
    )
    # Place a gitignored JUnit report ONLY in source_root (absent from committed snapshot)
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    _git(repo, env, "add", ".gitignore")
    _git(repo, env, "commit", "-q", "-m", "Ignore build directory")
    head_sha = _git(repo, env, "rev-parse", "HEAD")
    head_ts = float(_git(repo, env, "show", "-s", "--format=%ct", "HEAD"))

    valid_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1">'
        '<testcase name="test_demo_hp_01" classname="tests.test_demo_integration"/>'
        "</testsuite></testsuites>\n"
    )
    failing_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1" failures="1">'
        '<testcase name="test_demo_hp_01" classname="tests.test_demo_integration">'
        '<failure message="snapshot failure"/>'
        "</testcase>"
        "</testsuite></testsuites>\n"
    )
    (repo / "build").mkdir(parents=True, exist_ok=True)
    src_xml = repo / "build" / "demo.xml"
    src_xml.write_text(valid_xml, encoding="utf-8")

    hld_text = (
        repo / ".devtool" / "epic" / "stale_rpt_epic" / "stale_rpt_epic.md"
    ).read_text(encoding="utf-8")
    test_env = _hermetic_env(home)

    snap_dir = tmp_path / "detached_snap"
    _git(repo, env, "worktree", "add", "--detach", str(snap_dir), head_sha)
    try:
        assert not (snap_dir / "build" / "demo.xml").exists()

        # Probe A1: stale source_root report whose mtime predates HEAD commit is rejected
        stale_ts = head_ts - 60.0
        os.utime(src_xml, (stale_ts, stale_ts))
        assert (
            rer._resolve_report_path(
                "build/demo.xml", snap_dir, repo, spec_command="true"
            )
            == "build/demo.xml"
        )
        old_cwd = Path.cwd()
        os.chdir(snap_dir)
        try:
            with (
                mock.patch.dict(os.environ, test_env, clear=True),
                pytest.raises(rer.PreconditionFailedError) as exc_info,
            ):
                rer.collect_facts(
                    snap_dir,
                    "stale_rpt_epic",
                    base_sha,
                    hld_text,
                    30,
                    source_root=repo,
                )
        finally:
            os.chdir(old_cwd)
        assert "check_bdd_traceability.py" in exc_info.value.gate

        # Probe A2: fresh source_root report is STILL rejected when cmd explicitly declares output/--junitxml
        fresh_ts = head_ts + 5.0
        os.utime(src_xml, (fresh_ts, fresh_ts))
        explicit_cmd = 'python3 -c "pass" --junitxml=build/demo.xml'
        explicit_hld = hld_text.replace(
            "Integration results: true -> build/demo.xml",
            f"Integration results: {explicit_cmd} -> build/demo.xml",
        )
        assert (
            rer._resolve_report_path(
                "build/demo.xml", snap_dir, repo, spec_command=explicit_cmd
            )
            == "build/demo.xml"
        )
        old_cwd = Path.cwd()
        os.chdir(snap_dir)
        try:
            with (
                mock.patch.dict(os.environ, test_env, clear=True),
                pytest.raises(rer.PreconditionFailedError) as explicit_exc,
            ):
                rer.collect_facts(
                    snap_dir,
                    "stale_rpt_epic",
                    base_sha,
                    explicit_hld,
                    30,
                    source_root=repo,
                )
        finally:
            os.chdir(old_cwd)
        assert "check_bdd_traceability.py" in explicit_exc.value.gate

        # Probe A3: fresh pre-seeded source_root report with no-op `true` stays compatible
        assert rer._resolve_report_path(
            "build/demo.xml", snap_dir, repo, spec_command="true"
        ) == str(src_xml)
        old_cwd = Path.cwd()
        os.chdir(snap_dir)
        try:
            with mock.patch.dict(os.environ, test_env, clear=True):
                _audit_out, results_out = rer.collect_facts(
                    snap_dir,
                    "stale_rpt_epic",
                    base_sha,
                    hld_text,
                    30,
                    source_root=repo,
                )
        finally:
            os.chdir(old_cwd)
        assert "check_bdd_traceability.py" in results_out

        # Probe A4: report generated inside snap_root ALWAYS takes precedence over fresh source_root report
        failing_hex = failing_xml.encode("utf-8").hex()
        write_failing_cmd = (
            'python3 -c "import pathlib; '
            "p = pathlib.Path('build/demo.xml'); "
            "p.parent.mkdir(parents=True, exist_ok=True); "
            f"p.write_bytes(bytes.fromhex('{failing_hex}'))\""
        )
        precedence_hld = hld_text.replace(
            "Integration results: true -> build/demo.xml",
            f"Integration results: {write_failing_cmd} -> build/demo.xml",
        )
        old_cwd = Path.cwd()
        os.chdir(snap_dir)
        try:
            with (
                mock.patch.dict(os.environ, test_env, clear=True),
                pytest.raises(rer.PreconditionFailedError) as snap_exc,
            ):
                rer.collect_facts(
                    snap_dir,
                    "stale_rpt_epic",
                    base_sha,
                    precedence_hld,
                    30,
                    source_root=repo,
                )
        finally:
            os.chdir(old_cwd)
        assert "check_bdd_traceability.py" in snap_exc.value.gate
        assert (
            rer._resolve_report_path(
                "build/demo.xml", snap_dir, repo, spec_command="true"
            )
            == "build/demo.xml"
        )

        # Probe B: pre-existing untracked report in non-detached checkout not updated by `true` fails closed
        old_cwd = Path.cwd()
        os.chdir(repo)
        try:
            with (
                mock.patch.dict(os.environ, test_env, clear=True),
                pytest.raises(rer.PreconditionFailedError) as stale_exc,
            ):
                rer.collect_facts(
                    repo,
                    "stale_rpt_epic",
                    base_sha,
                    hld_text,
                    30,
                )
        finally:
            os.chdir(old_cwd)
        assert "stale pre-existing untracked report" in stale_exc.value.reason
    finally:
        _git(repo, env, "worktree", "remove", "--force", str(snap_dir))


def test_local_adhoc_review_enforces_common_verdict_classifier(
    tmp_path: Path,
) -> None:
    """run_local ad-hoc mode enforces classify_review_attempt and exits 2 on invalid verdicts."""
    repo, home, _env, base_sha = _write_ready_epic_repo(
        tmp_path,
        epic_slug="local_cls_epic",
        task_status="todo",
    )

    invalid_replies = [
        (
            "finding_free_changes_required",
            "Position: concerns\n"
            "Strongest-Objection: missing details\n"
            "Top-3-Risks:\n"
            "1. risk\n"
            "Verdict: CHANGES REQUIRED\n",
            "CHANGES REQUIRED with 0 parsed findings",
        ),
        (
            "scope_disclaiming_pass",
            "The diff is empty. This verdict covers that empty delta only; "
            "it does not sign off the architecture.\n"
            "Position: approve\n"
            "Strongest-Objection: none\n"
            "Top-3-Risks:\n"
            "1. none\n"
            "Verdict: PASS\n",
            "scope-disclaiming PASS",
        ),
        (
            "invalid_position",
            "Position: maybe_later\n"
            "Strongest-Objection: none\n"
            "Top-3-Risks:\n"
            "1. none\n"
            "Verdict: PASS\n",
            "invalid Position",
        ),
    ]

    reviews_dir = repo / "build" / "reviews"
    for label, reply_text, expected_reason in invalid_replies:
        payloads: list[dict[str, Any]] = []
        server, host, _thread = _start_fake_ollama_server(
            payloads, reply_text=reply_text
        )
        try:
            rc, _out, err = _run_rer_in_process(
                repo,
                home,
                [
                    "run",
                    "--base",
                    base_sha,
                    "--cli",
                    "ollama",
                    "--model",
                    "qwen2.5-coder:32b",
                    "--host",
                    host,
                ],
            )
        finally:
            server.shutdown()
            server.server_close()

        assert rc == 2, f"{label}: expected exit 2, got {rc}\n{err}"
        assert expected_reason in err, (
            f"{label}: missing {expected_reason!r} in:\n{err}"
        )
        md_files = list(reviews_dir.glob("*.md")) if reviews_dir.exists() else []
        assert not md_files, f"{label}: bogus triage .md written: {md_files}"

    # Valid PASS still succeeds with exit 0 and writes triage .md
    ok_payloads: list[dict[str, Any]] = []
    server, host, _thread = _start_fake_ollama_server(ok_payloads)
    try:
        rc_ok, out_ok, err_ok = _run_rer_in_process(
            repo,
            home,
            [
                "run",
                "--base",
                base_sha,
                "--cli",
                "ollama",
                "--model",
                "qwen2.5-coder:32b",
                "--host",
                host,
            ],
        )
    finally:
        server.shutdown()
        server.server_close()

    assert rc_ok == 0, err_ok
    assert "Verdict: PASS" in out_ok or "PASS" in out_ok
    assert list(reviews_dir.glob("*_adhoc_*.md"))


def test_format_effective_precheck_env_allowlist_redaction() -> None:
    """_format_effective_precheck_env only discloses plain PORT/HOST values and redacts every other matched env var."""
    formatted = rer._format_effective_precheck_env(
        {
            "PORT": "5432",
            "HOST": "127.0.0.1",
            "DB_PORT": "5433",
            "REDIS_HOST": "localhost",
            "DB_HOST": "admin:pw@db.internal",
            "POSTGRES_HOST": "postgres://u:pw@db.internal:5432/app",
            "DATABASE_URL": "postgres://user:secret@localhost:5432/app",
            "DB_PWD": "supersecretpwd",
            "REDIS_AUTH": "redis-auth-secret",
            "DB_CREDENTIALS": "user:credpass",
            "POSTGRES_USER": "pgadmin",
            "HOST_PASSWORD": "host-pw-secret",
            "UNRELATED_VAR": "ignored",
        }
    )
    assert "PORT=5432" in formatted
    assert "HOST=127.0.0.1" in formatted
    assert "DB_PORT=5433" in formatted
    assert "REDIS_HOST=localhost" in formatted
    for redacted_key in (
        "DB_HOST",
        "POSTGRES_HOST",
        "DATABASE_URL",
        "DB_PWD",
        "REDIS_AUTH",
        "DB_CREDENTIALS",
        "POSTGRES_USER",
        "HOST_PASSWORD",
    ):
        assert f"{redacted_key}=<set>" in formatted, formatted
    for leaked in (
        "supersecretpwd",
        "redis-auth-secret",
        "credpass",
        "pgadmin",
        "host-pw-secret",
        "admin:pw",
        "postgres://",
        "UNRELATED_VAR",
    ):
        assert leaked not in formatted, f"{leaked!r} leaked in: {formatted}"

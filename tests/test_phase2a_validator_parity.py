"""Unit and integration tests for Phase 2A (Cluster C3): Stage 2 & Stage 3 validator parity.

Covers observations:
- #2067: Accept single-line L<n> anchors in R5 symbol grounding and surgical anchors
- #2097: Strip fenced code blocks and deduplicate scenario IDs in inject_bdd_scenarios / covers_of
- #2099, #2304: Reject sync_contracts.py diff-check when .agents/contract_map.json or contract_sync.json is in Allowed files
- #2108: Exempt (Gate 5) checkboxes from pre-Gate-5 done-gate lock
- #2116: Pre-verify git add -N on untracked Allowed files in run_task_checks.py verify
- #2162: DAG-aware ancestor (new) files in check_task_contract.py --design and check_epic_readiness.py
- #2190: Accept .devtool/features/ (and features/done/) task mirrors in run_task_checks.py
- #2208: Skip R5 symbol grounding on status: done tasks in check_epic_readiness.py
- #2278: Reject unsatisfiable grep -c ... | pipelines under bash -o pipefail when Expect requires exit 0
- #2280: Anchor R5b /api/ route regex and exclude source/config/doc paths and /src/ segments
- #2281: Warn in check_epic_readiness.py when later task changes interface/constructor symbol used by earlier (new) test file
- #2282: Require Cargo.lock in Allowed files when Cargo.toml is modified and Cargo.lock is tracked (unless cargo --locked)
- #2284: Validate check_bdd_traceability.py plan requires both --scenarios and --tasks flags
- #2286, #2298: Support Integration results (needs: ...) and fail closed on malformed Integration results directives
- #2292: Reject per-task # tier: C2 rows whose Needs env var is marked deferred/blocked upstream in HLD
- #2296: Forbid minting unregistered [PREFIX-XX-NN] scenario IDs in review-fixer briefs and cross-model-review/SKILL.md
"""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
from unittest import mock

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
KIT_SCRIPTS = REPO_ROOT / "scripts"

for _p in (str(IMPL_SCRIPTS), str(KIT_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import audit_epic  # noqa: E402
import check_bdd_traceability as cbt  # noqa: E402
import check_epic_readiness as cer  # noqa: E402
import check_task_contract as ctc  # noqa: E402
import run_external_review as rer  # noqa: E402
import run_task_checks as rtc  # noqa: E402
import sync_task_status as sts  # noqa: E402
import task_contract as tc  # noqa: E402
from test_check_epic_readiness import build_ready_epic  # noqa: E402

TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _init_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Tester")
    (root / ".gitignore").write_text("build/\n", encoding="utf-8")
    (root / "tool.py").write_text("def run():\n    return 0\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(root, "add", ".gitignore", "tool.py", "README.md")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _run_ctc(root: Path, *argv: str | Path) -> tuple[int, str, str]:
    prev = Path.cwd()
    out, err = io.StringIO(), io.StringIO()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = ctc.main([str(a) for a in argv])
            except SystemExit as exc:
                code = int(exc.code) if exc.code is not None else 0
    finally:
        os.chdir(prev)
    return code, out.getvalue(), err.getvalue()


def _run_rtc(root: Path, *argv: str | Path) -> tuple[int, str, str]:
    prev = Path.cwd()
    out, err = io.StringIO(), io.StringIO()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = rtc.main([str(a) for a in argv])
            except SystemExit as exc:
                code = int(exc.code) if exc.code is not None else 0
    finally:
        os.chdir(prev)
    return code, out.getvalue(), err.getvalue()


def _base_hld(
    extra_plan: str = "",
    env_text: str = "Local hermetic environment. DEMO_VAR, D3NEXUS_KIT, TEST_DB_URL.",
) -> str:
    return (
        "# Demo Epic\n\n"
        "## Integration Test Plan\n\n"
        "Protected paths: scripts/verify.sh\n\n"
        "Integration results: python3 tool.py all -> build/all.xml\n"
        f"{extra_plan}\n"
        "## Verification Environment\n\n"
        f"{env_text}\n"
    )


def _base_task(
    *,
    task_id: str = "task_01",
    status: str = "todo",
    epic: str = "demo",
    allowed: str = "- `tool.py`",
    rows: str | None = None,
    dod: str = "- [ ] Verified (V2, V3, V4, V5)\n",
    deps: str = "",
    extra_sections: str = "",
) -> str:
    if rows is None:
        rows = (
            "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |\n"
            "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `mypy --strict tool.py` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |\n"
        )
    dep_sec = f"\n## Dependencies & Blockers\n\n{deps}\n" if deps else ""
    return (
        f'---\nid: "{task_id}"\nstatus: "{status}"\nepic: "{epic}"\n'
        'priority: "high"\ncompletedAt: null\n---\n\n'
        f"# {task_id}\n\n"
        f"## Files\n\nAllowed files:\n{allowed}\n\nRead-only context:\n- `README.md`\n\n"
        f"{extra_sections}"
        f"## Verification\n\n{TABLE_HEAD}{rows}\n"
        f"## Definition of Done\n\n{dod}\n"
        "## Stop and Report If\n\n- Unexpected error.\n\n"
        "## Decisions Already Made\n\n- Grounded architecture choice.\n"
        f"{dep_sec}"
    )


# ---------------------------------------------------------------------------
# 1(a). Integration results directive parity (#2286, #2298)
# ---------------------------------------------------------------------------


def test_integration_results_non_live_needs_and_fail_closed_malformed(
    tmp_path: Path,
) -> None:
    """#2286, #2298: Support Integration results (needs: ...) and fail closed on malformed qualifiers."""
    hld_valid = _base_hld(
        extra_plan=(
            "Integration results (needs: D3NEXUS_KIT, TEST_DB_URL): python3 tool.py db -> build/db.xml\n"
            "Integration results (live, needs: DEMO_VAR): python3 tool.py live -> build/live.xml\n"
        )
    )
    specs = tc.parse_integration_result_specs(hld_valid)
    assert len(specs) == 3
    assert specs[0] == tc.IntegrationResultSpec(
        "python3 tool.py all", "build/all.xml", live=False, needs=()
    )
    assert specs[1] == tc.IntegrationResultSpec(
        "python3 tool.py db",
        "build/db.xml",
        live=False,
        needs=("D3NEXUS_KIT", "TEST_DB_URL"),
    )
    assert specs[2] == tc.IntegrationResultSpec(
        "python3 tool.py live", "build/live.xml", live=True, needs=("DEMO_VAR",)
    )
    results = tc.parse_integration_results(hld_valid)
    assert len(results) == 3
    assert "python3 tool.py db -> build/db.xml" in results

    repo = _init_repo(tmp_path / "repo")
    hld_path = _write(repo, ".devtool/epic/demo/demo.md", hld_valid)
    task_path = _write(repo, ".devtool/epic/demo/task_01.md", _base_task())
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "valid hld")

    rc_ok, out_ok, _ = _run_ctc(
        repo, "--design", "--hld", hld_path, "--tasks", task_path
    )
    assert rc_ok == 0, out_ok

    # Non-live (needs: MISSING_ENV_DOC) fails if missing from Verification Environment
    hld_undoc = _base_hld(
        extra_plan="Integration results (needs: UNDOCUMENTED_VAR): python3 tool.py db -> build/db.xml\n"
    )
    hld_path.write_text(hld_undoc, encoding="utf-8")
    rc_undoc, out_undoc, _ = _run_ctc(
        repo, "--design", "--hld", hld_path, "--tasks", task_path
    )
    assert rc_undoc == 1
    assert "UNDOCUMENTED_VAR" in out_undoc

    # Malformed qualifiers fail closed in BOTH check_task_contract.py and check_epic_readiness.py
    for bad_line in (
        "Integration results (live): python3 tool.py x -> build/x.xml",
        "Integration results (bogus: DEMO_VAR): python3 tool.py x -> build/x.xml",
        "integration results: python3 tool.py x -> build/x.xml",
        "Integration results (needs: bad_lower): python3 tool.py x -> build/x.xml",
    ):
        hld_path.write_text(_base_hld(extra_plan=bad_line + "\n"), encoding="utf-8")
        rc_bad, out_bad, _ = _run_ctc(
            repo, "--design", "--hld", hld_path, "--tasks", task_path
        )
        assert rc_bad == 1, (
            f"Expected check_task_contract failure for {bad_line!r}: {out_bad}"
        )
        assert "Integration results" in out_bad

    # Readiness R6 / R1 also fails closed on malformed Integration results line
    ready_root = tmp_path / "ready_repo"
    _git(ready_root.parent, "init", "-q", str(ready_root))
    _git(ready_root, "config", "user.email", "t@e.example")
    _git(ready_root, "config", "user.name", "T")
    build_ready_epic(ready_root)
    ready_hld = ready_root / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"
    ready_hld.write_text(
        ready_hld.read_text(encoding="utf-8").replace(
            "Integration results: python3 tool.py int -> build/test-results/int.xml",
            "Integration results: python3 tool.py int -> build/test-results/int.xml\n"
            "Integration results (invalid_qualifier): python3 tool.py other -> build/test-results/o.xml",
        ),
        encoding="utf-8",
    )
    ctx = cer.load_context(ready_root, "demo_epic")
    r6_findings = cer.check_gate4_coverage(ctx)
    assert any(
        f.severity == "FAIL" and "Integration results" in f.message for f in r6_findings
    )


def test_collect_facts_enforces_non_live_needs_and_audit_tracks_amendments(
    tmp_path: Path,
) -> None:
    """#2286, #2298: run_external_review collect_facts checks non-live spec.needs and audit_epic tracks them."""
    repo = _init_repo(tmp_path / "ext_repo")
    hld_str = (
        "# Demo\n\n## Integration Test Plan\n\n"
        "Protected paths: scripts/verify.sh\n"
        "Integration results (needs: REQ_EXT_VAR): python3 tool.py db -> build/db.xml\n\n"
        "## Verification Environment\n\nRequires REQ_EXT_VAR.\n"
    )
    _write(repo, ".devtool/epic/demo/demo.md", hld_str)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base epic")
    base_sha = _git(repo, "rev-parse", "HEAD").strip()

    env_unset = {k: v for k, v in os.environ.items() if k != "REQ_EXT_VAR"}
    with (
        mock.patch.dict(os.environ, env_unset, clear=True),
        mock.patch(
            "run_external_review.run_gate",
            return_value=(0, "### Evidence\nNone\nResult: PASS\n", ""),
        ),
        pytest.raises(rer.PreconditionFailedError, match="REQ_EXT_VAR"),
    ):
        rer.collect_facts(repo, "demo", base_sha, hld_str, timeout=10)

    env_set = {**env_unset, "REQ_EXT_VAR": "postgres://localhost/test"}
    with (
        mock.patch.dict(os.environ, env_set, clear=True),
        mock.patch(
            "run_external_review.run_gate", return_value=(0, "ok", "")
        ) as mock_gate,
    ):
        _, facts = rer.collect_facts(repo, "demo", base_sha, hld_str, timeout=10)
        assert "PASS: python3 tool.py db" in facts
        assert any(
            "Integration: python3 tool.py db" in str(c[0][0])
            for c in mock_gate.call_args_list
        )

    # audit_epic hld_amendments detects edit on Integration results (needs: ...) line
    _write(
        repo,
        ".devtool/epic/demo/demo.md",
        hld_str.replace("python3 tool.py db", "python3 tool.py db --fast"),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "amend integration results needs")
    amendments = audit_epic.hld_amendments(repo, ".devtool/epic/demo", base_sha)
    assert amendments and "Integration results changed since base" in amendments[0]


# ---------------------------------------------------------------------------
# 1(b). Anchored R5b /api/ route regex (#2280)
# ---------------------------------------------------------------------------


def test_r5b_anchored_route_regex_excludes_source_paths_and_keeps_http_routes(
    tmp_path: Path,
) -> None:
    """#2280: R5b ignores workspace paths like features/sharing/api/src/routes.rs and flags real /api/ routes."""
    repo = tmp_path / "r5b_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@e.example")
    _git(repo, "config", "user.name", "T")
    build_ready_epic(repo)

    t1 = repo / ".devtool" / "epic" / "demo_epic" / "task_1.md"
    t1_feat = repo / ".devtool" / "features" / "task_1.md"
    prose_add = (
        "\nTouches `features/sharing/api/src/routes.rs`, `./api/handler.ts`, "
        "`packages/core/api/client.dart`, `/api/routes.rs`, `/api/config.json`, "
        "and calls genuine `/api/v1/missing-quota` plus `http://localhost:8080/api/v2/ungrounded`.\n"
    )
    t1.write_text(
        t1.read_text(encoding="utf-8").replace(
            "Requirement text for task 1.", "Requirement text for task 1." + prose_add
        ),
        encoding="utf-8",
    )
    t1_feat.write_text(
        t1.read_text(encoding="utf-8").replace(
            "](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"
        ),
        encoding="utf-8",
    )
    ctx = cer.load_context(repo, "demo_epic")
    r5b = [f for f in cer.check_grounding(ctx) if f.check == "R5b"]
    messages = "\n".join(f.message for f in r5b)
    assert "/api/v1/missing-quota" in messages
    assert "http://localhost:8080/api/v2/ungrounded" in messages
    for false_pos in ("routes.rs", "handler.ts", "client.dart", "config.json", "/src/"):
        assert false_pos not in messages


# ---------------------------------------------------------------------------
# 1(c). Accept single-line L<n> anchors in R5 symbol grounding (#2067)
# ---------------------------------------------------------------------------


def test_r5_accepts_single_line_anchors_and_surgical_anchors_accept_single_line(
    tmp_path: Path,
) -> None:
    """#2067: Single-line `L769` anchors pass R5 symbol grounding and >200-line surgical anchor check."""
    repo = tmp_path / "r5_line_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@e.example")
    _git(repo, "config", "user.name", "T")
    build_ready_epic(repo)

    long_py = (
        "\n".join(f"x_{i} = {i}" for i in range(1, 225))
        + "\ndef existing_fn():\n    return 1\n"
    )
    _write(repo, "src/big_mod.py", long_py)
    _git(repo, "add", "src/big_mod.py")
    _git(repo, "commit", "-q", "-m", "add big_mod")

    t1 = repo / ".devtool" / "epic" / "demo_epic" / "task_1.md"
    t1_feat = repo / ".devtool" / "features" / "task_1.md"
    updated = (
        t1.read_text(encoding="utf-8")
        .replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `src/big_mod.py` (L210)",
        )
        .replace(
            "- **Target Files & Symbols**:\n  - `tool.py`: `run`",
            "- **Target Files & Symbols**:\n  - `tool.py`: `run`, `L1`\n  - `src/big_mod.py`: `L210`, new `added_helper()`",
        )
        .replace("`ruff check tool.py`", "`ruff check tool.py src/big_mod.py`")
        .replace("`mypy tool.py`", "`mypy tool.py src/big_mod.py`")
    )
    t1.write_text(updated, encoding="utf-8")
    t1_feat.write_text(
        updated.replace("](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"),
        encoding="utf-8",
    )

    ctx = cer.load_context(repo, "demo_epic")
    findings = cer.run_checks(ctx)
    fails = [f for f in findings if f.severity == "FAIL"]
    assert fails == [], f"Unexpected failures: {fails}"


# ---------------------------------------------------------------------------
# 1(d). Reject unsatisfiable grep -c ... | under bash -o pipefail (#2278)
# ---------------------------------------------------------------------------


def test_reject_unsatisfiable_grep_count_pipe_with_exit_zero(tmp_path: Path) -> None:
    """#2278: Reject `grep -c ... |` without `|| true` when Expect requires exit 0."""
    repo = _init_repo(tmp_path / "grep_repo")
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())

    bad_rows = (
        "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `grep -c FORBIDDEN README.md \\| grep -qx 0` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `mypy --strict tool.py` | exit 0 | — |\n"
        "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |\n"
    )
    t_bad = _write(repo, ".devtool/epic/demo/task_01.md", _base_task(rows=bad_rows))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "grep task")

    rc_bad, out_bad, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", t_bad)
    assert rc_bad == 1
    assert "task_01:V2" in out_bad
    assert "! grep -q" in out_bad

    # Safe alternatives pass: `! grep -q`, `(grep -c ... || true) | ...`, downstream `cmd | grep -c`
    good_rows = (
        "| V1 | RED | `python3 tool.py red \\| grep -c fail` | exit 1 | — |\n"
        "| V2 | GREEN | `! grep -q FORBIDDEN README.md && (grep -c x README.md \\|\\| true) \\| grep -qx 0` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `mypy --strict tool.py` | exit 0 | — |\n"
        "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |\n"
    )
    t_bad.write_text(_base_task(rows=good_rows), encoding="utf-8")
    rc_ok, out_ok, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", t_bad)
    assert rc_ok == 0, out_ok


# ---------------------------------------------------------------------------
# 1(e). Reject sync_contracts.py diff-check when contract carriers in Allowed files (#2099, #2304)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "carrier", (".agents/contract_map.json", ".agents/contract_sync.json")
)
def test_reject_sync_contracts_diff_check_when_carrier_in_allowed_files(
    tmp_path: Path, carrier: str
) -> None:
    """#2099, #2304: Forbid sync_contracts.py diff-check in task Verification when carrier is in Allowed files."""
    repo = _init_repo(tmp_path / f"sc_{Path(carrier).stem}")
    _write(repo, carrier, "{}\n")
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "add carrier")

    rows_bad = (
        "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py && mypy --strict tool.py` | exit 0 | — |\n"
        '| V4 | TIER-B | `python3 "$D3NEXUS_KIT/skills/sync-shared-contracts/resources/scripts/sync_contracts.py" diff-check --base-ref main --allow-dirty` | exit 0 | — |\n'
        "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |\n"
    )
    task = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(allowed=f"- `tool.py`\n- `{carrier}`", rows=rows_bad),
    )
    rc_bad, out_bad, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_bad == 1
    assert "task_01:V4" in out_bad
    assert "diff-check" in out_bad
    assert "sync_contracts.py check" in out_bad

    # Replacing diff-check with `sync_contracts.py check --strict` passes
    rows_ok = rows_bad.replace(
        "diff-check --base-ref main --allow-dirty", "check --strict --domain demo"
    )
    task.write_text(
        _base_task(allowed=f"- `tool.py`\n- `{carrier}`", rows=rows_ok),
        encoding="utf-8",
    )
    rc_ok, out_ok, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_ok == 0, out_ok


# ---------------------------------------------------------------------------
# 1(f). Exempt (Gate 5) checkboxes (#2108) & flag deferred live tier: C2 rows (#2292)
# ---------------------------------------------------------------------------


def test_gate5_checkbox_exempt_from_done_gate_while_vn_checkbox_still_enforced(
    tmp_path: Path,
) -> None:
    """#2108: Unchecked `- [ ] ... (Gate 5)` passes evaluate_done_gate, sync_task done, check_task_contract, and audit_epic."""
    repo = _init_repo(tmp_path / "gate5_repo")
    _write(repo, "tests/.gitkeep", "")
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        "# Demo\n\n## Integration Test Plan\n\nIntegration test roots: tests/\nProtected paths: scripts/verify.sh\n"
        "Integration results: python3 tool.py all -> build/all.xml\n\n## Verification Environment\n\nLocal.\n",
    )
    _write(repo, ".devtool/epic/demo/bdd_scenarios.md", "# Scenarios\n")
    rows = "| V1 | GREEN | `true` | exit 0 | — |\n"
    dod_initial = (
        "- [ ] Automated check passes (V1)\n"
        "- [ ] Human confirms visual animation on device (Gate 5)\n"
    )
    t_content = (
        '---\nid: "task_01_ui"\nstatus: "in-progress"\nepic: "demo"\ncompletedAt: null\n---\n\n'
        "# Task 01\n\n"
        "## Files\n\nAllowed files:\n- `feature.txt` (new)\n\nRead-only context:\n- `README.md`\n\n"
        f"## Verification\n\n{TABLE_HEAD}{rows}\nRED: n/a — pure config\n\n"
        f"## Definition of Done\n\n{dod_initial}\n"
        "## Stop and Report If\n\n- Error.\n\n"
        "## Decisions Already Made\n\n- Grounded.\n"
    )
    epic_task = _write(repo, ".devtool/epic/demo/task_01_ui.md", t_content)
    feat_task = _write(repo, ".devtool/features/task_01_ui.md", t_content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "packaged")
    base_sha = _git(repo, "rev-parse", "HEAD").strip()

    _write(repo, "feature.txt", "implemented\n")
    rc_v, out_v, _ = _run_rtc(repo, "verify", epic_task)
    assert rc_v == 0, out_v

    # Still fails condition 9 while V1 checkbox is unchecked
    assert any("condition 9" in f for f in tc.evaluate_done_gate(epic_task))

    # Tick ONLY (V1), leaving (Gate 5) unchecked `- [ ]`
    dod_v1_ticked = (
        "- [x] Automated check passes (V1) — exit 0\n"
        "- [ ] Human confirms visual animation on device (Gate 5)\n"
    )
    ticked_content = t_content.replace(dod_initial, dod_v1_ticked)
    epic_task.write_text(ticked_content, encoding="utf-8")
    feat_task.write_text(ticked_content, encoding="utf-8")

    assert tc.evaluate_done_gate(epic_task) == []

    # sync_task_status.py marks task done cleanly
    written, _ = sts.sync_task([repo], "task_01_ui", "done")
    assert written

    # check_task_contract.py accepts done task with unchecked (Gate 5)
    rc_c, out_c, _ = _run_ctc(repo, "--hld", hld, "--tasks", epic_task)
    assert rc_c == 0, out_c

    # Commit task + evidence and verify audit_epic passes and surfaces Gate 5 item
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Complete task 01")
    sections, failed = audit_epic.build_report(repo, "demo", base_sha)
    assert not failed, sections
    sec_map = dict(sections)
    assert any("Gate 5" in item for item in sec_map["Gate 5 items"])


def test_deferred_live_tier_c2_row_rejected_in_design_mode(tmp_path: Path) -> None:
    """#2292: check_task_contract.py --design rejects per-task # tier: C2 row when HLD marks Needs deferred/blocked."""
    repo = _init_repo(tmp_path / "c2_deferred_repo")
    hld_deferred = _base_hld(
        extra_plan="Integration results (live, needs: FLUTTER_DEVICE): flutter test integration_test/app_test.dart -> build/live.json\n",
        env_text="- `FLUTTER_DEVICE`: real device ID — blocked upstream until external staging association files are served (deferred to Gate 5).",
    )
    hld = _write(repo, ".devtool/epic/demo/demo.md", hld_deferred)
    rows = (
        "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py && mypy --strict tool.py` | exit 0 | — |\n"
        "| V4 | TIER-C | `python3 tool.py live # tier: C2` | exit 0; results build/live.xml | FLUTTER_DEVICE |\n"
    )
    task = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(rows=rows, dod="- [ ] Done (V2, V3, V4)\n"),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "deferred c2")

    rc, out, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc == 1
    assert "task_01:V4" in out
    assert "FLUTTER_DEVICE" in out
    assert "Integration results (live, needs:" in out


# ---------------------------------------------------------------------------
# 1(g). Cargo.toml + tracked Cargo.lock (#2282) & check_bdd_traceability.py plan flags (#2284)
# ---------------------------------------------------------------------------


def test_cargo_toml_requires_tracked_cargo_lock_unless_locked_flag(
    tmp_path: Path,
) -> None:
    """#2282: Tracked Cargo.lock must accompany Cargo.toml in Allowed files unless cargo commands pass --locked."""
    repo = _init_repo(tmp_path / "rust_lock_repo")
    _write(repo, "Cargo.toml", '[workspace]\nmembers = ["crates/api"]\n')
    _write(repo, "Cargo.lock", "# lockfile\n")
    _write(
        repo, "crates/api/Cargo.toml", '[package]\nname = "api"\nversion = "0.1.0"\n'
    )
    _write(repo, "crates/api/src/lib.rs", "pub fn ok() -> bool { true }\n")
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed rust workspace")

    rust_rows = (
        "| V1 | RED | `cargo test -p api` | exit 101 | — |\n"
        "| V2 | GREEN | `cargo test -p api` | exit 0 | — |\n"
        "| V3 | TIER-B | `cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo check --workspace` | exit 0 | — |\n"
        "| V4 | TIER-C | `cargo test -p api` | exit 0; results build/out.xml | — |\n"
    )
    task = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(
            allowed="- `crates/api/Cargo.toml`\n- `crates/api/src/lib.rs`",
            rows=rust_rows,
            dod="- [ ] Rust checks pass (V2, V3, V4)\n",
        ),
    )
    rc_fail, out_fail, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_fail == 1
    assert "Cargo.lock" in out_fail

    # Adding Cargo.lock passes
    task.write_text(
        _base_task(
            allowed="- `crates/api/Cargo.toml`\n- `Cargo.lock`\n- `crates/api/src/lib.rs`",
            rows=rust_rows,
            dod="- [ ] Rust checks pass (V2, V3, V4)\n",
        ),
        encoding="utf-8",
    )
    rc_lock_ok, out_lock_ok, _ = _run_ctc(
        repo, "--design", "--hld", hld, "--tasks", task
    )
    assert rc_lock_ok == 0, out_lock_ok

    # Or using --locked on every non-fmt cargo subcommand passes without Cargo.lock
    locked_rows = (
        "| V1 | RED | `cargo test --locked -p api` | exit 101 | — |\n"
        "| V2 | GREEN | `cargo test --locked -p api` | exit 0 | — |\n"
        "| V3 | TIER-B | `cargo fmt --check && cargo clippy --locked --all-targets -- -D warnings && cargo check --locked --workspace` | exit 0 | — |\n"
        "| V4 | TIER-C | `cargo test --locked -p api` | exit 0; results build/out.xml | — |\n"
    )
    task.write_text(
        _base_task(
            allowed="- `crates/api/Cargo.toml`\n- `crates/api/src/lib.rs`",
            rows=locked_rows,
            dod="- [ ] Rust checks pass (V2, V3, V4)\n",
        ),
        encoding="utf-8",
    )
    rc_locked_flag, out_locked_flag, _ = _run_ctc(
        repo, "--design", "--hld", hld, "--tasks", task
    )
    assert rc_locked_flag == 0, out_locked_flag


def test_check_bdd_traceability_plan_requires_scenarios_and_tasks_flags(
    tmp_path: Path,
) -> None:
    """#2284: Verification rows calling check_bdd_traceability.py plan without --scenarios and --tasks fail."""
    repo = _init_repo(tmp_path / "bdd_flag_repo")
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())
    _write(repo, ".devtool/epic/demo/bdd_scenarios.md", "# Scenarios\n")

    rows_missing_flags = (
        "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py && mypy --strict tool.py` | exit 0 | — |\n"
        '| V4 | TIER-B | `python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan` | exit 0 | — |\n'
        "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |\n"
    )
    task = _write(
        repo, ".devtool/epic/demo/task_01.md", _base_task(rows=rows_missing_flags)
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "bdd flag task")

    rc_bad, out_bad, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_bad == 1
    assert "task_01:V4" in out_bad
    assert "--scenarios" in out_bad and "--tasks" in out_bad

    rows_with_flags = rows_missing_flags.replace(
        'check_bdd_traceability.py" plan`',
        'check_bdd_traceability.py" plan --scenarios .devtool/epic/demo/bdd_scenarios.md --tasks .devtool/epic/demo/task_01.md`',
    )
    task.write_text(_base_task(rows=rows_with_flags), encoding="utf-8")
    rc_ok, out_ok, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_ok == 0, out_ok


# ---------------------------------------------------------------------------
# 1(h). Pre-verify git add -N (#2116) & accept .devtool/features/ mirror (#2190)
# ---------------------------------------------------------------------------


def test_run_task_checks_verify_stages_intent_to_add_and_accepts_features_mirror(
    tmp_path: Path,
) -> None:
    """#2116, #2190: run_task_checks verify runs git add -N on new Allowed files and accepts features mirror."""
    repo = _init_repo(tmp_path / "rtc_repo")
    # Formatter script that inspects `git ls-files '*.txt'` and fails if 'UNFORMATTED' appears
    fmt_script = _write(
        repo,
        "scripts/check_tracked_txt.py",
        "import pathlib, subprocess, sys\n"
        "files = subprocess.check_output(['git', 'ls-files', '*.txt'], text=True).splitlines()\n"
        "bad = [f for f in files if pathlib.Path(f).is_file() and 'UNFORMATTED' in pathlib.Path(f).read_text()]\n"
        "sys.exit(1 if bad else 0)\n",
    )
    assert fmt_script.is_file()
    _write(
        repo,
        ".devtool/epic/demo/demo.md",
        "# Demo\n\n## Integration Test Plan\n\nProtected paths: scripts/check_tracked_txt.py\n"
        "Integration test roots: tests/\n"
        "Integration results: python3 tool.py all -> build/all.xml\n\n"
        "## Verification Environment\n\nLocal.\n",
    )
    _write(repo, ".devtool/epic/demo/bdd_scenarios.md", "# Scenarios\n")
    rows = (
        "| V1 | RED | `test -f new_doc.txt` | exit non-zero | — |\n"
        "| V2 | GREEN | `test -f new_doc.txt` | exit 0 | — |\n"
        "| V3 | TIER-B | `python3 scripts/check_tracked_txt.py` | exit 0 | — |\n"
    )
    t_body = (
        '---\nid: "task_01_new"\nstatus: "in-progress"\nepic: "demo"\ncompletedAt: null\n---\n\n'
        "# Task 01\n\n"
        "## Files\n\nAllowed files:\n- `new_doc.txt` (new)\n\nRead-only context:\n- `README.md`\n\n"
        f"## Verification\n\n{TABLE_HEAD}{rows}\n"
        "## Definition of Done\n\n- [ ] Formatted new doc (V2, V3)\n\n"
        "## Stop and Report If\n\n- Error.\n\n"
        "## Decisions Already Made\n\n- Grounded.\n"
    )
    _write(repo, ".devtool/epic/demo/task_01_new.md", t_body)
    feat_mirror = _write(repo, ".devtool/features/task_01_new.md", t_body)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "packaged")

    # 1. Run RED passing `.devtool/features/task_01_new.md` (#2190)
    rc_red, out_red, err_red = _run_rtc(repo, "red", feat_mirror)
    assert rc_red == 0, out_red + err_red

    # 2. Write UNFORMATTED untracked new_doc.txt -> verify MUST catch it via git add -N (#2116)
    _write(repo, "new_doc.txt", "UNFORMATTED content\n")
    rc_v_fail, out_v_fail, _ = _run_rtc(repo, "verify", feat_mirror)
    assert rc_v_fail == 1, out_v_fail
    assert "V3 TIER-B FAIL" in out_v_fail
    # Nothing staged into --cached (intent-to-add only)
    assert _git(repo, "diff", "--cached", "--name-only") == ""

    # 3. Fix formatting -> verify passes, SCOPE passes, patch_id recorded
    _write(repo, "new_doc.txt", "clean formatted content\n")
    rc_v_ok, out_v_ok, _ = _run_rtc(repo, "verify", feat_mirror)
    assert rc_v_ok == 0, out_v_ok
    assert "SCOPE SCOPE PASS" in out_v_ok

    # Tick DoD in features mirror only -> status via features mirror passes!
    feat_mirror.write_text(
        t_body.replace(
            "- [ ] Formatted new doc (V2, V3)",
            "- [x] Formatted new doc (V2, V3) — exit 0",
        ),
        encoding="utf-8",
    )
    rc_st, out_st, _ = _run_rtc(repo, "status", feat_mirror)
    assert rc_st == 0, out_st
    assert "done gate: PASS" in out_st


# ---------------------------------------------------------------------------
# 2(a) & 2(b). DAG-aware (new) files (#2162), cross-wave symbol check (#2281), and done-task R5 skip (#2208)
# ---------------------------------------------------------------------------


def test_dag_ancestor_new_files_cross_wave_interface_warn_and_done_task_r5_skip(
    tmp_path: Path,
) -> None:
    """#2162, #2281, #2208: Ancestor (new) allowed in child task, cross-wave interface warn, and done R5 skip."""
    repo = tmp_path / "dag_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@e.example")
    _git(repo, "config", "user.name", "T")
    build_ready_epic(repo)
    _write(
        repo,
        "src/auth.py",
        "class AuthLocalDataSource:\n    def get_token(self) -> str:\n        return ''\n",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed auth")

    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    feat_dir = repo / ".devtool" / "features"
    hld_path = epic_dir / "demo_epic.en.md"

    # Task 1 creates `src/session_store.py (new)` AND `tests/test_auth_fake.py (new)` referencing `AuthLocalDataSource`
    t1_text = (epic_dir / "task_1.md").read_text(encoding="utf-8")
    t1_text = (
        t1_text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `src/session_store.py` (new)\n- `tests/test_auth_fake.py` (new)",
        )
        .replace(
            "Requirement text for task 1.",
            "Creates fake implementing `AuthLocalDataSource` in `tests/test_auth_fake.py`.",
        )
        .replace(
            "`ruff check tool.py`",
            "`ruff check tool.py src/session_store.py tests/test_auth_fake.py`",
        )
        .replace(
            "`mypy tool.py`",
            "`mypy tool.py src/session_store.py tests/test_auth_fake.py`",
        )
    )
    (epic_dir / "task_1.md").write_text(t1_text, encoding="utf-8")
    (feat_dir / "task_1.md").write_text(
        t1_text.replace("](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"),
        encoding="utf-8",
    )

    # Task 2 (Blocked by Task 1) modifies `src/session_store.py` WITHOUT `(new)` (#2162)
    # AND extends interface `AuthLocalDataSource` WITHOUT listing `tests/test_auth_fake.py` (#2281)
    t2_text = (epic_dir / "task_2.md").read_text(encoding="utf-8")
    t2_text = (
        t2_text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `src/auth.py`\n- `src/session_store.py`",
        )
        .replace(
            "- **Target Files & Symbols**:\n  - `tool.py`: `run`",
            "- **Target Files & Symbols**:\n  - `tool.py`: `run`\n"
            "  - `src/auth.py`: `AuthLocalDataSource` — add abstract interface method `clear_session()`",
        )
        .replace(
            "`ruff check tool.py`",
            "`ruff check tool.py src/auth.py src/session_store.py`",
        )
        .replace("`mypy tool.py`", "`mypy tool.py src/auth.py src/session_store.py`")
    )
    (epic_dir / "task_2.md").write_text(t2_text, encoding="utf-8")
    (feat_dir / "task_2.md").write_text(
        t2_text.replace("](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"),
        encoding="utf-8",
    )

    # #2162: check_task_contract.py --design passes for Task 2 editing Task 1's (new) file
    rc_ctc, out_ctc, _ = _run_ctc(
        repo,
        "--design",
        "--hld",
        hld_path,
        "--tasks",
        epic_dir / "task_1.md",
        epic_dir / "task_2.md",
    )
    assert rc_ctc == 0, out_ctc

    # Without `Blocked by`, editing an uncreated sibling (new) file MUST still fail
    t2_unblocked = t2_text.replace("- Blocked by [Task 1](task_1.md)", "- None")
    (epic_dir / "task_2.md").write_text(t2_unblocked, encoding="utf-8")
    rc_unblocked, out_unblocked, _ = _run_ctc(
        repo,
        "--design",
        "--hld",
        hld_path,
        "--tasks",
        epic_dir / "task_1.md",
        epic_dir / "task_2.md",
    )
    assert rc_unblocked == 1
    assert "src/session_store.py" in out_unblocked
    # Restore Blocked by
    (epic_dir / "task_2.md").write_text(t2_text, encoding="utf-8")

    # #2281: check_epic_readiness emits R5 WARN for `tests/test_auth_fake.py` missing from Task 2 Allowed files
    ctx = cer.load_context(repo, "demo_epic")
    r5_findings = cer.check_grounding(ctx)
    r5_warns = [f for f in r5_findings if f.severity == "WARN"]
    assert any(
        "AuthLocalDataSource" in f.message and "tests/test_auth_fake.py" in f.message
        for f in r5_warns
    ), f"Expected #2281 cross-wave warning, got: {r5_findings}"

    # #2208: If Task 1 is marked `status: "done"` and `tool.py` later renames `run` -> `execute`,
    # Task 1 (done) is skipped by R5 symbol grounding while Task 2 (todo) still fails on stale `run`!
    _write(repo, "tool.py", "def execute():\n    pass\n")
    t1_done = (
        t1_text.replace('status: "todo"', 'status: "done"')
        .replace("completedAt: null", 'completedAt: "2026-12-07T00:00:00Z"')
        .replace("- [ ] All checks pass", "- [x] All checks pass")
    )
    (epic_dir / "task_1.md").write_text(t1_done, encoding="utf-8")
    ctx_after_rename = cer.load_context(repo, "demo_epic")
    r5_after = [
        f
        for f in cer.check_grounding(ctx_after_rename)
        if f.check == "R5" and f.severity == "FAIL"
    ]
    assert not any("task_1.md" in f.message for f in r5_after), r5_after
    assert any("task_2.md" in f.message and "run" in f.message for f in r5_after), (
        r5_after
    )


# ---------------------------------------------------------------------------
# 2(c). Strip fenced code blocks and deduplicate in inject_bdd_scenarios (#2097)
# ---------------------------------------------------------------------------


def test_inject_bdd_scenarios_ignores_fenced_covers_and_deduplicates(
    tmp_path: Path,
) -> None:
    """#2097: inject_bdd_scenarios and covers_of ignore Covers: inside ``` / ~~~ fences and deduplicate IDs."""
    canonical = {
        "DEMO-HP-01": [
            "Scenario: [DEMO-HP-01] [Tier A - Unit] First scenario",
            "  Given x",
            "  Then y",
        ],
        "DEMO-HP-02": [
            "Scenario: [DEMO-HP-02] [Tier C - Integration] Second scenario",
            "  Given a",
            "  Then b",
        ],
    }
    task_md = (
        "# Task 1\n\n"
        "Covers: DEMO-HP-01, DEMO-HP-02, DEMO-HP-01\n\n"
        "```rust\n"
        "// Header comment inside embedded code:\n"
        "// Covers: [FAKE-ID-99], [DEMO-HP-01]\n"
        "Covers: FAKE-ID-99, DEMO-HP-02\n"
        "fn main() {}\n"
        "```\n\n"
        "~~~python\n"
        "Covers: ANOTHER-FAKE-01\n"
        "~~~\n\n"
        "### BDD SCENARIOS\n\n"
        "Covers: DEMO-HP-01, DEMO-HP-02\n\n"
        "```gherkin\n"
        "Scenario: stale\n"
        "```\n"
    )
    rendered = sts.inject_bdd_scenarios(task_md, canonical, "bdd_scenarios.md")
    assert rendered.count("Scenario: [DEMO-HP-01]") == 1
    assert rendered.count("Scenario: [DEMO-HP-02]") == 1
    assert rendered.index("Scenario: [DEMO-HP-01]") < rendered.index(
        "Scenario: [DEMO-HP-02]"
    )

    # Also verify cbt.covers_of ignores fenced Covers: lines
    tmp_task = tmp_path / "task_covers_test.md"
    tmp_task.write_text(task_md, encoding="utf-8")
    assert cbt.covers_of(tmp_task) == ["DEMO-HP-01", "DEMO-HP-02"]


# ---------------------------------------------------------------------------
# 2(d). Forbid minting unregistered [PREFIX-XX-NN] scenario IDs in review-fixer (#2296)
# ---------------------------------------------------------------------------


def test_review_fixer_brief_and_cross_model_review_skill_forbid_unregistered_bdd_tags(
    tmp_path: Path,
) -> None:
    """#2296: review-fixer brief and cross-model-review/SKILL.md forbid coining unregistered [PREFIX-XX-NN] IDs."""
    repo = _init_repo(tmp_path / "brief_repo")
    home_dir = tmp_path / "home"
    home_dir.mkdir()
    env = dict(os.environ)
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(home_dir)
    env["WORKSPACE_ROOT"] = str(repo)

    proc = subprocess.run(
        [
            sys.executable,
            str(KIT_SCRIPTS / "resume_context.py"),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "review-fixer",
            "--epic",
            "demo",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "[PREFIX-XX-NN]" in proc.stdout
    assert "bdd_scenarios.md" in proc.stdout
    assert "stale reference" in proc.stdout

    cmr_text = (REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "[PREFIX-XX-NN]" in cmr_text
    assert "bdd_scenarios.md" in cmr_text

    # Hard byte/word caps remain respected
    assert len((REPO_ROOT / "rules" / "CRITICAL_RULES.md").read_bytes()) <= 8192
    assert (
        len(
            (REPO_ROOT / "rules" / "CRITICAL_RULES.md")
            .read_text(encoding="utf-8")
            .split()
        )
        <= 1000
    )
    assert (
        len(
            (REPO_ROOT / "skills" / "dev-lifecycle" / "SKILL.md")
            .read_text(encoding="utf-8")
            .split()
        )
        <= 2500
    )
    assert (
        len(
            (REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md")
            .read_text(encoding="utf-8")
            .split()
        )
        <= 4500
    )
    assert (
        len((REPO_ROOT / "skills" / "dev-designer" / "SKILL.md").read_bytes()) <= 22528
    )

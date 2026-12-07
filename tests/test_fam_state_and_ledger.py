"""TDD suite for Full Auto Mode state engine, pivot-key resolver, and decision ledger.

Covers BDD scenarios:
- FAM-HP-01
- FAM-EC-01
- FAM-EC-02
- FAM-ST-01
- FAM-AR-01
- FAM-FR-01
"""

from __future__ import annotations

import builtins
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
FULL_AUTO_PATH = SCRIPTS_DIR / "full_auto_mode.py"
BIN_D3NEXUS = REPO_ROOT / "bin" / "d3nexus"


def _load_full_auto() -> Any:
    """Dynamically load scripts/full_auto_mode.py (fails test cleanly in RED phase)."""
    if not FULL_AUTO_PATH.is_file():
        pytest.fail(f"Expected module missing: {FULL_AUTO_PATH}")
    mod_name = "full_auto_mode"
    existing = sys.modules.get(mod_name)
    if existing is not None and getattr(existing, "__file__", None) == str(
        FULL_AUTO_PATH
    ):
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, str(FULL_AUTO_PATH))
    assert spec is not None and spec.loader is not None
    mod: ModuleType = importlib.util.module_from_spec(spec)
    parent = str(SCRIPTS_DIR)
    inserted = False
    if parent not in sys.path:
        sys.path.insert(0, parent)
        inserted = True
    try:
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    finally:
        if inserted:
            try:
                sys.path.remove(parent)
            except ValueError:
                pass
    return mod


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"
    return res.stdout.strip()


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "fam-test@example.com")
    _git(repo, "config", "user.name", "FAM Test")
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "Initial commit")


def _run_d3nexus(
    cwd: Path,
    *args: str,
    stdin_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BIN_D3NEXUS), *args],
        cwd=cwd,
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )


def _valid_decision_payload(
    *,
    trigger: str = "DEBATABLE_TRADEOFF",
    reported_location: str = "src/playlist/queue_reducer.py:142",
    symbol: str | None = "reduce_shuffle_queue",
    category: str | None = "RUNTIME_SAFETY",
    rationale: str = "Option B eliminates cursor drift while staying within Tier-1 Spec.",
    decided_by_persona: str = "ai_architect_reviewer",
    options: list[dict[str, str]] | None = None,
    selected_option: str = "B",
    stage: str = "cross_model_review",
    round_num: int = 2,
    contract_gap_note: str | None = None,
) -> dict[str, Any]:
    if options is None:
        options = [
            {
                "id": "A",
                "summary": "Clamp index inline inside reducer",
                "tradeoffs": "Smallest diff, risks repeat drift",
            },
            {
                "id": "B",
                "summary": "Anchor playback cursor on immutable track ID",
                "tradeoffs": "Touches 2 functions; eliminates index drift class",
            },
        ]
    return {
        "stage": stage,
        "round": round_num,
        "trigger": trigger,
        "reported_location": reported_location,
        "symbol": symbol,
        "category": category,
        "decided_by_persona": decided_by_persona,
        "decided_by_model": "gemini-4-argon-high",
        "options": options,
        "selected_option": selected_option,
        "rationale": rationale,
        "contract_gap_note": contract_gap_note,
    }


# ---------------------------------------------------------------------------
# Tier C Integration Scenarios: FAM-HP-01, FAM-EC-01, FAM-EC-02,
# FAM-ST-01, FAM-AR-01, FAM-FR-01
# ---------------------------------------------------------------------------


class TestFamStateAndLedger_Integration:
    """Tier C integration suite for Full Auto Mode state engine and Decision Ledger."""

    def test_fam_hp_01_arming_worktree_resolution_and_monotonic_decisions(
        self, tmp_path: Path
    ) -> None:
        """[FAM-HP-01] Arming resolves primary repo state across linked worktrees and records monotonic Role 2.1 decisions."""
        repo = tmp_path / "primary_repo"
        _init_git_repo(repo, branch="main")

        wt = repo / ".worktrees" / "playlist_core"
        _git(repo, "worktree", "add", "-q", "-b", "epic/playlist-core", str(wt), "main")

        arm_res = _run_d3nexus(
            repo,
            "full-auto",
            "on",
            "--epics",
            "playlist-core,album-playback",
            "--base",
            "main",
            "--for",
            "12",
        )
        assert arm_res.returncode == 0, (
            f"full-auto on failed: {arm_res.stderr}\n{arm_res.stdout}"
        )

        state_path = repo / ".devtool" / "state" / "full_auto_mode.json"
        assert state_path.is_file()
        state = json.loads(state_path.read_text(encoding="utf-8"))
        assert state["armed"] is True
        assert state["target_epics"] == ["playlist-core", "album-playback"]
        assert state["base_branch"] == "main"
        assert state["bootstrap_stage1_wildcard"] is False

        payload_1 = _valid_decision_payload(
            trigger="FIX_LOOP",
            reported_location="src/playlist/queue_reducer.py:142",
            symbol="reduce_shuffle_queue",
            rationale="Pivots to immutable track-ID cursor anchor to stop shuffle drift.",
        )
        payload_2 = _valid_decision_payload(
            trigger="DEBATABLE_TRADEOFF",
            reported_location="src/playlist/cache.py:88",
            symbol="evict_lru_entry",
            rationale="Preserves bounded memory cap without mutating public cache API.",
            contract_gap_note="GAP-12: document optional TTL header in next contract release",
        )

        # First log-decision via stdin from inside the linked worktree
        log_1 = _run_d3nexus(
            wt,
            "full-auto",
            "log-decision",
            "--epic",
            "playlist-core",
            stdin_text=json.dumps(payload_1),
        )
        assert log_1.returncode == 0, f"log-decision #1 failed: {log_1.stderr}"
        rec_1 = json.loads(log_1.stdout)
        assert rec_1["decision_id"] == "FAD-01"

        # Second log-decision via --from-json file (outside worktree so worktree stays spotless)
        payload_file = tmp_path / "decision2.json"
        payload_file.write_text(json.dumps(payload_2), encoding="utf-8")
        log_2 = _run_d3nexus(
            wt,
            "full-auto",
            "log-decision",
            "--epic",
            "playlist-core",
            "--from-json",
            str(payload_file),
        )
        assert log_2.returncode == 0, f"log-decision #2 failed: {log_2.stderr}"
        rec_2 = json.loads(log_2.stdout)
        assert rec_2["decision_id"] == "FAD-02"

        # Bind SHA on FAD-01 from inside the linked worktree
        bind_res = _run_d3nexus(
            wt,
            "full-auto",
            "bind-sha",
            "--epic",
            "playlist-core",
            "--decision-id",
            "FAD-01",
            "--commit-sha",
            "a1b2c3d4",
        )
        assert bind_res.returncode == 0, f"bind-sha failed: {bind_res.stderr}"
        bound = json.loads(bind_res.stdout)
        assert bound["decision_id"] == "FAD-01"
        assert bound["applied_commit_sha"] == "a1b2c3d4"

        # Worktree must remain completely clean (zero untracked or dirty tracked files)
        assert _git(wt, "status", "--porcelain") == ""
        assert not (wt / ".devtool" / "state" / "full_auto_mode.json").exists()

        ledger_path = (
            repo / ".devtool" / "state" / "full_auto_decisions.playlist-core.jsonl"
        )
        assert ledger_path.is_file()
        lines = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 2
        assert [row["decision_id"] for row in lines] == ["FAD-01", "FAD-02"]
        assert lines[0]["applied_commit_sha"] == "a1b2c3d4"
        assert lines[1]["applied_commit_sha"] is None

        # Render report from inside the linked worktree
        report_res = _run_d3nexus(
            wt,
            "full-auto",
            "render-report",
            "--epics",
            "playlist-core",
        )
        assert report_res.returncode == 0, f"render-report failed: {report_res.stderr}"
        report = report_res.stdout
        assert "## Autonomous Circuit-Breaker Decisions" in report
        assert "FAD-01" in report
        assert "FAD-02" in report
        assert "a1b2c3d4" in report
        assert "Pivots to immutable track-ID cursor anchor" in report
        assert "Preserves bounded memory cap" in report
        assert "GAP-12" in report

    @pytest.mark.parametrize(
        ("location", "symbol", "category", "expected"),
        [
            (
                "src/playlist/queue_reducer.py:142",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py:168",
                "reduce_shuffle_queue",
                "RUNTIME_SAFETY",
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "`./src/playlist/queue_reducer.py:142-155`",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py#reduce_shuffle_queue",
                None,
                "RUNTIME_SAFETY",
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "docs/spec.md:10",
                None,
                "CONTRACT_SCHEMA_VIOLATION",
                "docs/spec.md::CONTRACT_SCHEMA_VIOLATION",
            ),
            (
                "docs/spec.md:45",
                None,
                "contract_schema_violation",
                "docs/spec.md::CONTRACT_SCHEMA_VIOLATION",
            ),
            (
                "docs/spec.md#L10-L45",
                None,
                "CONTRACT_SCHEMA_VIOLATION",
                "docs/spec.md::CONTRACT_SCHEMA_VIOLATION",
            ),
            (
                "src/playlist/queue_reducer.py:L142",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py:L142-L155",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py (line 142)",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py (lines 142-155)",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "`src/playlist/queue_reducer.py` (line 142)",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py, line 142",
                "reduce_shuffle_queue",
                None,
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py#reduce_shuffle_queue:L142",
                None,
                "RUNTIME_SAFETY",
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "src/playlist/queue_reducer.py#reduce_shuffle_queue (line 142)",
                None,
                "RUNTIME_SAFETY",
                "src/playlist/queue_reducer.py::reduce_shuffle_queue",
            ),
            (
                "docs/spec.md#L10-L45 (lines 10-45)",
                None,
                "CONTRACT_SCHEMA_VIOLATION",
                "docs/spec.md::CONTRACT_SCHEMA_VIOLATION",
            ),
            (
                "README.md:5",
                None,
                None,
                "README.md::<file-scope>",
            ),
            (
                "src/a.py:142 (reduce_queue)",
                None,
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "src/a.py:168 (reduce_queue)",
                "reduce_queue",
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "`src/a.py:142` (`reduce_queue`)",
                None,
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "src/a.py:142 (armed branch)",
                None,
                "RUNTIME_SAFETY",
                "src/a.py::RUNTIME_SAFETY",
            ),
            (
                "src/a.py:142-150, 160",
                "reduce_queue",
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "src/a.py:L142-L150, L160-L170",
                "reduce_queue",
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "src/a.py lines 10-20",
                "reduce_queue",
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "`src/a.py` lines 10-20, 35",
                "reduce_queue",
                None,
                "src/a.py::reduce_queue",
            ),
            (
                "app/(marketing)/page.tsx:42",
                "HeroSection",
                None,
                "app/(marketing)/page.tsx::HeroSection",
            ),
        ],
    )
    def test_fam_ec_01_compute_pivot_key_purely_structural_zero_fs_reads(
        self,
        monkeypatch: pytest.MonkeyPatch,
        location: str,
        symbol: str | None,
        category: str | None,
        expected: str,
    ) -> None:
        """[FAM-EC-01] compute_pivot_key performs purely structural normalization with zero filesystem reads."""
        fam = _load_full_auto()

        def _forbid(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("compute_pivot_key must perform zero filesystem reads")

        monkeypatch.setattr(builtins, "open", _forbid)
        monkeypatch.setattr(Path, "open", _forbid)
        monkeypatch.setattr(Path, "read_text", _forbid)
        monkeypatch.setattr(Path, "read_bytes", _forbid)
        monkeypatch.setattr(Path, "exists", _forbid)
        monkeypatch.setattr(Path, "is_file", _forbid)

        actual = fam.compute_pivot_key(location, symbol=symbol, category=category)
        assert actual == expected

    def test_fam_ec_01_line_shifted_fix_loop_triggers_pivot_exhausted(
        self, tmp_path: Path
    ) -> None:
        """[FAM-EC-01] Shifted FIX_LOOP location with same structural symbol/category hits PIVOT_EXHAUSTED_FIX_LOOP."""
        fam = _load_full_auto()
        repo = tmp_path / "repo"
        _init_git_repo(repo)
        fam.arm_full_auto(repo, epics=["playlist-core"], base_branch="main")

        # Notice src/playlist/queue_reducer.py and docs/spec.md do NOT exist on disk
        assert not (repo / "src" / "playlist" / "queue_reducer.py").exists()
        assert not (repo / "docs" / "spec.md").exists()

        key_r2 = fam.compute_pivot_key(
            "src/playlist/queue_reducer.py:142", symbol="reduce_shuffle_queue"
        )
        key_r3 = fam.compute_pivot_key(
            "src/playlist/queue_reducer.py:168", symbol="reduce_shuffle_queue"
        )
        assert key_r2 == key_r3 == "src/playlist/queue_reducer.py::reduce_shuffle_queue"

        doc_k1 = fam.compute_pivot_key(
            "docs/spec.md:10", category="CONTRACT_SCHEMA_VIOLATION"
        )
        doc_k2 = fam.compute_pivot_key(
            "docs/spec.md:45", category="CONTRACT_SCHEMA_VIOLATION"
        )
        assert doc_k1 == doc_k2 == "docs/spec.md::CONTRACT_SCHEMA_VIOLATION"

        # First pivot attempt allowed; second attempt on shifted line rejected
        assert fam.record_pivot_attempt(repo, key_r2) == (True, 1)
        assert fam.record_pivot_attempt(repo, key_r3) == (False, 1)

        # Non-symbol Markdown category pivot follows identical +1 cap
        assert fam.record_pivot_attempt(repo, doc_k1) == (True, 1)
        assert fam.record_pivot_attempt(repo, doc_k2) == (False, 1)

    def test_fam_ec_02_stage1_wildcard_containment_and_bind_epic(
        self, tmp_path: Path
    ) -> None:
        """[FAM-EC-02] Stage 1 wildcard blocks cross-epic leakage and completion until bind-epic locks the slug."""
        fam = _load_full_auto()
        repo = tmp_path / "repo"
        _init_git_repo(repo)

        # Mutually exclusive validation
        with pytest.raises(ValueError, match="mutually exclusive|required"):
            fam.arm_full_auto(repo, epics=["a"], stage1_bootstrap=True)
        with pytest.raises(ValueError, match="required"):
            fam.arm_full_auto(repo, epics=[], stage1_bootstrap=False)

        arm_res = _run_d3nexus(repo, "full-auto", "on", "--stage1-bootstrap")
        assert arm_res.returncode == 0, arm_res.stderr

        raw = json.loads(
            (repo / ".devtool" / "state" / "full_auto_mode.json").read_text(
                encoding="utf-8"
            )
        )
        assert raw["armed"] is True
        assert raw["target_epics"] == []
        assert raw["bootstrap_stage1_wildcard"] is True

        # Before bind-epic: strict checks reject both unrelated and target epic; wildcard allowed only explicitly
        assert (
            fam.is_full_auto_armed(repo, "other-epic", allow_stage1_wildcard=False)
            is False
        )
        assert (
            fam.is_full_auto_armed(repo, "new-audio-epic", allow_stage1_wildcard=False)
            is False
        )
        assert (
            fam.is_raw_armed_for_epic(repo, "other-epic", allow_stage1_wildcard=False)
            is False
        )
        assert fam.is_full_auto_armed(repo, None, allow_stage1_wildcard=True) is True
        assert fam.is_raw_armed_for_epic(repo, None, allow_stage1_wildcard=True) is True

        # complete_epic MUST fail closed while target_epics is empty (no vacuous [] == [] auto-disarm)
        with pytest.raises(ValueError, match="target_epics"):
            fam.complete_epic(repo, "new-audio-epic")

        # Lock concrete slug via CLI bind-epic
        bind_res = _run_d3nexus(
            repo, "full-auto", "bind-epic", "--epic", "new-audio-epic"
        )
        assert bind_res.returncode == 0, bind_res.stderr

        bound_state = json.loads(
            (repo / ".devtool" / "state" / "full_auto_mode.json").read_text(
                encoding="utf-8"
            )
        )
        assert bound_state["target_epics"] == ["new-audio-epic"]
        assert bound_state["bootstrap_stage1_wildcard"] is False

        # Post-bind: new-audio-epic is strictly armed while other-epic remains isolated
        assert (
            fam.is_full_auto_armed(repo, "new-audio-epic", allow_stage1_wildcard=False)
            is True
        )
        assert (
            fam.is_full_auto_armed(repo, "other-epic", allow_stage1_wildcard=False)
            is False
        )

        # Rebinding to a different epic or binding while disarmed must raise ValueError
        with pytest.raises(ValueError):
            fam.bind_stage1_epic(repo, "other-epic")
        fam.disarm_full_auto(repo, reason="manual_off")
        with pytest.raises(ValueError, match="not armed"):
            fam.bind_stage1_epic(repo, "new-audio-epic")

    def test_fam_st_01_ttl_expiry_triggers_clean_hard_halt_preserving_completed(
        self, tmp_path: Path
    ) -> None:
        """[FAM-ST-01] TTL expiry at a transition boundary triggers clean TTL_EXPIRED Hard-Halt preserving state."""
        fam = _load_full_auto()
        repo = tmp_path / "repo"
        _init_git_repo(repo)

        t_arm = datetime(2026, 12, 8, 0, 0, 0, tzinfo=timezone.utc)
        t_before = datetime(2026, 12, 8, 3, 59, 59, tzinfo=timezone.utc)
        t_expired = datetime(2026, 12, 8, 4, 0, 1, tzinfo=timezone.utc)

        fam.arm_full_auto(
            repo,
            epics=["playlist-core", "album-playback"],
            base_branch="main",
            ttl_hours=4.0,
            now_utc=t_arm,
        )
        fam.complete_epic(
            repo,
            "playlist-core",
            stacked_child="album-playback",
            stacked_base="epic/playlist-core",
            now_utc=t_before,
        )

        # Before expiry: not halted, remains armed
        assert fam.enforce_ttl_or_halt(repo, "album-playback", now_utc=t_before) == (
            False,
            None,
        )
        assert fam.is_full_auto_armed(repo, "album-playback", now_utc=t_before) is True

        # After expiry for an UNSELECTED epic: MUST NOT disarm or halt the active queue
        assert fam.enforce_ttl_or_halt(repo, "unrelated-epic", now_utc=t_expired) == (
            False,
            None,
        )
        still_raw = json.loads(
            (repo / ".devtool" / "state" / "full_auto_mode.json").read_text(
                encoding="utf-8"
            )
        )
        assert still_raw["armed"] is True

        # After expiry for targeted epic "album-playback": clean TTL_EXPIRED Hard-Halt
        halted, payload = fam.enforce_ttl_or_halt(
            repo, "album-playback", now_utc=t_expired
        )
        assert halted is True
        assert payload is not None
        assert payload["halt_code"] == "TTL_EXPIRED"
        assert "/full-auto-on --for" in payload["message"]

        state = json.loads(
            (repo / ".devtool" / "state" / "full_auto_mode.json").read_text(
                encoding="utf-8"
            )
        )
        assert state["armed"] is False
        assert state["disarmed_reason"] == "TTL_EXPIRED"
        assert state["completed_epics"] == ["playlist-core"]
        assert state["target_epics"] == ["playlist-core", "album-playback"]
        assert state["stacked_bases"] == {"album-playback": "epic/playlist-core"}

        # Verify pending_decision.json blocker recorded for album-playback
        pd_path = repo / ".devtool" / "state" / "pending_decision.json"
        assert pd_path.is_file()
        pd = json.loads(pd_path.read_text(encoding="utf-8"))
        assert pd["active"] is True
        entry = pd["decisions"]["album-playback"]
        assert entry["kind"] == "blocker"
        assert "/full-auto-on --for" in entry["reason"]
        assert (
            "Ready-to-Land Completed Epics (Partial Queue Recovery)" in entry["reason"]
        )
        assert "playlist-core" in entry["reason"]

        # Verify checkpoint recorded on heartbeat mirror
        hb_path = repo / ".devtool" / "state" / "album-playback.heartbeat.json"
        assert hb_path.is_file()
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
        assert hb["checkpoint"]["event"] == "full_auto_ttl_expired"
        assert hb["checkpoint"]["persona"] == "orchestrator"
        assert hb["checkpoint"]["next_step"] == "TTL_EXPIRED"

        # Re-checking after disarm is an idempotent no-op
        assert fam.enforce_ttl_or_halt(repo, "album-playback", now_utc=t_expired) == (
            False,
            None,
        )

    def test_fam_ar_01_concurrent_log_decision_and_bind_sha_flock_serialization(
        self, tmp_path: Path
    ) -> None:
        """[FAM-AR-01] 6 concurrent log-decision and bind-sha processes serialize cleanly on .full_auto.lock."""
        repo = tmp_path / "repo"
        _init_git_repo(repo)
        assert (
            _run_d3nexus(
                repo, "full-auto", "on", "--epics", "playlist-core", "--base", "main"
            ).returncode
            == 0
        )

        worker_count = 6
        log_procs: list[tuple[int, subprocess.Popen[str]]] = []
        for idx in range(worker_count):
            payload = _valid_decision_payload(
                trigger="DEBATABLE_TRADEOFF",
                reported_location=f"src/worker_{idx}.py:{10 + idx}",
                symbol=f"handle_item_{idx}",
                rationale=f"Worker {idx} chose immutable reducer transition.",
            )
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(BIN_D3NEXUS),
                    "full-auto",
                    "log-decision",
                    "--epic",
                    "playlist-core",
                ],
                cwd=repo,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(payload))
            proc.stdin.close()
            log_procs.append((idx, proc))

        allocated_ids: list[str] = []
        for idx, proc in log_procs:
            stdout, stderr = proc.communicate(timeout=30)
            assert proc.returncode == 0, f"log worker {idx} failed: {stderr}"
            record = json.loads(stdout)
            allocated_ids.append(record["decision_id"])

        expected_ids = [f"FAD-{i:02d}" for i in range(1, worker_count + 1)]
        assert sorted(allocated_ids) == expected_ids

        # Concurrently bind unique SHAs across all 6 decisions
        sha_map = {
            dec_id: f"deadbeef{i:02d}" for i, dec_id in enumerate(expected_ids, start=1)
        }
        bind_procs: list[tuple[str, subprocess.Popen[str]]] = []
        for dec_id, sha in sha_map.items():
            proc = subprocess.Popen(
                [
                    sys.executable,
                    str(BIN_D3NEXUS),
                    "full-auto",
                    "bind-sha",
                    "--epic",
                    "playlist-core",
                    "--decision-id",
                    dec_id,
                    "--commit-sha",
                    sha,
                ],
                cwd=repo,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            bind_procs.append((dec_id, proc))

        for dec_id, proc in bind_procs:
            stdout, stderr = proc.communicate(timeout=30)
            assert proc.returncode == 0, f"bind worker {dec_id} failed: {stderr}"

        ledger_path = (
            repo / ".devtool" / "state" / "full_auto_decisions.playlist-core.jsonl"
        )
        raw_lines = [
            line
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(raw_lines) == worker_count
        parsed = [json.loads(line) for line in raw_lines]
        assert [row["decision_id"] for row in parsed] == expected_ids
        for row in parsed:
            assert row["applied_commit_sha"] == sha_map[row["decision_id"]]

        # Zero leftover .tmp staging files in .devtool/state
        leftover_tmps = list((repo / ".devtool" / "state").glob("*.tmp"))
        assert leftover_tmps == []

    @pytest.mark.parametrize(
        ("case_label", "overrides"),
        [
            ("non_role21_persona", {"decided_by_persona": "orchestrator"}),
            (
                "too_few_options",
                {
                    "options": [
                        {
                            "id": "A",
                            "summary": "Only one option",
                            "tradeoffs": "No alternative",
                        }
                    ],
                    "selected_option": "A",
                },
            ),
            (
                "too_many_options",
                {
                    "options": [
                        {"id": "A", "summary": "Opt A", "tradeoffs": "tA"},
                        {"id": "B", "summary": "Opt B", "tradeoffs": "tB"},
                        {"id": "C", "summary": "Opt C", "tradeoffs": "tC"},
                        {"id": "D", "summary": "Opt D", "tradeoffs": "tD"},
                    ],
                    "selected_option": "B",
                },
            ),
            ("empty_whitespace_rationale", {"rationale": "   \t\n  "}),
            (
                "fix_loop_missing_symbol_and_category",
                {
                    "trigger": "FIX_LOOP",
                    "reported_location": "src/queue.py:44",
                    "symbol": None,
                    "category": None,
                },
            ),
            ("unknown_selected_option", {"selected_option": "Z"}),
        ],
    )
    def test_fam_fr_01_decision_ledger_rejects_invalid_payloads(
        self,
        tmp_path: Path,
        case_label: str,
        overrides: dict[str, Any],
    ) -> None:
        """[FAM-FR-01] Decision Ledger fails closed on non-Role-2.1 personas, bad option counts, or empty rationales."""
        fam = _load_full_auto()
        repo = tmp_path / f"repo_{case_label}"
        _init_git_repo(repo)
        fam.arm_full_auto(repo, epics=["playlist-core"], base_branch="main")

        bad_payload = _valid_decision_payload(**overrides)

        with pytest.raises(ValueError):
            fam.log_decision(repo, "playlist-core", bad_payload)

        cli_res = _run_d3nexus(
            repo,
            "full-auto",
            "log-decision",
            "--epic",
            "playlist-core",
            stdin_text=json.dumps(bad_payload),
        )
        assert cli_res.returncode != 0

        ledger_path = (
            repo / ".devtool" / "state" / "full_auto_decisions.playlist-core.jsonl"
        )
        if ledger_path.exists():
            non_empty = [
                ln
                for ln in ledger_path.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            assert non_empty == []


def test_fam_hp_01_arming_worktree_resolution_and_monotonic_decisions(
    tmp_path: Path,
) -> None:
    """[FAM-HP-01] Module-level alias preserving V1 node ID selector."""
    TestFamStateAndLedger_Integration().test_fam_hp_01_arming_worktree_resolution_and_monotonic_decisions(
        tmp_path
    )


# ---------------------------------------------------------------------------
# Additional unit & integration coverage: stacked bases, complete-epic, extra round, status/off
# ---------------------------------------------------------------------------


def test_resolve_stacked_base_single_linear_diamond_and_conflict(
    tmp_path: Path,
) -> None:
    """resolve_stacked_base_for_epic handles single, linear, diamond merge, and conflict abort cleanly."""
    fam = _load_full_auto()
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="main")

    # Branch epic/core-auth adds auth.txt
    _git(repo, "checkout", "-q", "-b", "epic/core-auth", "main")
    (repo / "auth.txt").write_text("auth v1\n", encoding="utf-8")
    _git(repo, "add", "auth.txt")
    _git(repo, "commit", "-q", "-m", "Add auth")

    # Branch epic/playlist-core off main (incomparable with epic/core-auth) adds playlist.txt
    _git(repo, "checkout", "-q", "-b", "epic/playlist-core", "main")
    (repo / "playlist.txt").write_text("playlist v1\n", encoding="utf-8")
    _git(repo, "add", "playlist.txt")
    _git(repo, "commit", "-q", "-m", "Add playlist")

    # Branch epic/playlist-v2 stacked linearly on epic/playlist-core
    _git(repo, "checkout", "-q", "-b", "epic/playlist-v2", "epic/playlist-core")
    (repo / "playlist_v2.txt").write_text("playlist v2\n", encoding="utf-8")
    _git(repo, "add", "playlist_v2.txt")
    _git(repo, "commit", "-q", "-m", "Add playlist v2")

    # Return primary repo to main
    _git(repo, "checkout", "-q", "main")

    # 1. Single prerequisite
    assert fam.resolve_stacked_base_for_epic(repo, "child-a", ["epic/core-auth"]) == (
        "epic/core-auth",
        None,
    )

    # 2. Linear ancestry: epic/playlist-v2 already contains epic/playlist-core
    assert fam.resolve_stacked_base_for_epic(
        repo, "child-b", ["epic/playlist-core", "epic/playlist-v2"]
    ) == ("epic/playlist-v2", None)

    # 3. Incomparable diamond prerequisites -> deterministic synthetic base branch epic/album-playback-base
    base_ref, err = fam.resolve_stacked_base_for_epic(
        repo, "album_playback", ["epic/core-auth", "epic/playlist-core"]
    )
    assert err is None
    assert base_ref == "epic/album-playback-base"
    # Primary checkout must remain on main
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    # Both prerequisite tips must be ancestors of epic/album-playback-base
    _git(repo, "merge-base", "--is-ancestor", "epic/core-auth", base_ref)
    _git(repo, "merge-base", "--is-ancestor", "epic/playlist-core", base_ref)

    # 4. Conflicting diamond prerequisites -> clean abort and INCOMPARABLE_PREREQ_CONFLICT
    _git(repo, "checkout", "-q", "-b", "epic/conflict-a", "main")
    (repo / "shared.txt").write_text("version A\n", encoding="utf-8")
    _git(repo, "add", "shared.txt")
    _git(repo, "commit", "-q", "-m", "Conflict A")

    _git(repo, "checkout", "-q", "-b", "epic/conflict-b", "main")
    (repo / "shared.txt").write_text("version B\n", encoding="utf-8")
    _git(repo, "add", "shared.txt")
    _git(repo, "commit", "-q", "-m", "Conflict B")

    _git(repo, "checkout", "-q", "main")
    conflict_ref, conflict_err = fam.resolve_stacked_base_for_epic(
        repo, "conflict-child", ["epic/conflict-a", "epic/conflict-b"]
    )
    assert conflict_ref is None
    assert conflict_err is not None
    assert conflict_err.startswith("INCOMPARABLE_PREREQ_CONFLICT:")
    assert _git(repo, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert _git(repo, "status", "--porcelain") == ""


def test_complete_epic_extra_round_manual_off_and_partial_recovery(
    tmp_path: Path,
) -> None:
    """complete_epic auto-disarms on final target, extra round caps at 1, off/status/render-report work."""
    fam = _load_full_auto()
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="develop")

    # Non-git fallback climbs out of .worktrees/<slot>
    non_git_wt = tmp_path / "nongit_repo" / ".worktrees" / "demo_slot"
    non_git_wt.mkdir(parents=True)
    assert (
        fam.resolve_primary_repo_root(non_git_wt)
        == (tmp_path / "nongit_repo").resolve()
    )

    fam.arm_full_auto(
        repo, epics=["playlist_core", "album_playback"], base_branch="develop"
    )

    # Extra convergence round cap: 1 per epic
    assert fam.consume_arbiter_extra_round(repo, "playlist-core") is True
    assert fam.consume_arbiter_extra_round(repo, "playlist_core") is False

    # Create a certified Gate 4 receipt in parent worktree for partial recovery summary
    parent_wt = repo / ".worktrees" / "playlist_core"
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        "-b",
        "epic/playlist-core",
        str(parent_wt),
        "develop",
    )
    parent_sha = _git(parent_wt, "rev-parse", "HEAD")
    receipt_path = parent_wt / "build" / "quality" / "gate4_receipt.json"
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(
            {
                "profile": "epic",
                "status": "PASS",
                "gate4_complete": True,
                "repository_sha": parent_sha,
            }
        ),
        encoding="utf-8",
    )

    fam.log_decision(
        repo, "playlist-core", _valid_decision_payload(), commit_sha="cafe1234"
    )

    # Complete first epic -> remains armed until second epic finishes
    mid_res = _run_d3nexus(
        repo,
        "full-auto",
        "complete-epic",
        "--epic",
        "playlist-core",
        "--stacked-child",
        "album-playback",
        "--stacked-base",
        "epic/playlist-core",
    )
    assert mid_res.returncode == 0, mid_res.stderr
    mid_state = json.loads(mid_res.stdout)
    assert mid_state["armed"] is True
    assert mid_state["completed_epics"] == ["playlist-core"]
    assert mid_state["stacked_bases"] == {"album-playback": "epic/playlist-core"}

    # Render partial recovery report while second epic is still pending
    partial_res = _run_d3nexus(
        repo, "full-auto", "render-report", "--include-partial-recovery"
    )
    assert partial_res.returncode == 0, partial_res.stderr
    assert (
        "## Ready-to-Land Completed Epics (Partial Queue Recovery)"
        in partial_res.stdout
    )
    assert "playlist-core" in partial_res.stdout
    assert parent_sha in partial_res.stdout

    # Complete final epic -> deterministic auto-disarm with gate5_reached
    final_res = _run_d3nexus(
        repo, "full-auto", "complete-epic", "--epic", "album-playback"
    )
    assert final_res.returncode == 0, final_res.stderr
    final_state = json.loads(final_res.stdout)
    assert final_state["armed"] is False
    assert final_state["disarmed_reason"] == "gate5_reached"
    assert final_state["completed_epics"] == ["playlist-core", "album-playback"]

    # Re-arm and test manual off + status --json
    fam.arm_full_auto(repo, epics=["playlist-core"], base_branch="develop")
    off_res = _run_d3nexus(
        repo, "full-auto", "off", "--reason", "Operator requested interactive review"
    )
    assert off_res.returncode == 0, off_res.stderr

    status_res = _run_d3nexus(
        repo, "full-auto", "status", "--epic", "playlist-core", "--json"
    )
    assert status_res.returncode == 0, status_res.stderr
    status_obj = json.loads(status_res.stdout)
    assert status_obj["armed"] is False
    assert status_obj["armed_for_epic"] is False
    assert status_obj["disarmed_reason"] == "Operator requested interactive review"
    assert status_obj["total_decisions"] >= 1


def test_cli_inprocess_all_subcommands_and_error_guards(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """In-process CLI smoke and error-guard coverage across all full-auto subcommands."""
    fam = _load_full_auto()
    repo = tmp_path / "cli_repo"
    _init_git_repo(repo, branch="main")
    root_arg = str(repo)

    # Empty report before any decisions exist
    assert fam.main(["render-report", "--root", root_arg]) == 0
    assert "None (no autonomous circuit-breaker rulings" in capsys.readouterr().out

    # Arm in Stage 1 wildcard mode (--json and human output)
    assert fam.main(["on", "--root", root_arg, "--stage1-bootstrap", "--json"]) == 0
    armed_json = json.loads(capsys.readouterr().out)
    assert armed_json["bootstrap_stage1_wildcard"] is True

    # Re-arm human banner, then bind-epic (both human & idempotent --json)
    assert fam.main(["on", "--root", root_arg, "--stage1-bootstrap"]) == 0
    assert "[FULL-AUTO] ARMED (stage1-bootstrap)" in capsys.readouterr().out

    assert fam.main(["bind-epic", "--root", root_arg, "--epic", "alpha-core"]) == 0
    assert "alpha-core" in capsys.readouterr().out

    assert (
        fam.main(["bind-epic", "--root", root_arg, "--epic", "alpha-core", "--json"])
        == 0
    )
    assert json.loads(capsys.readouterr().out)["target_epics"] == ["alpha-core"]

    # Human status and --json status
    assert fam.main(["status", "--root", root_arg]) == 0
    assert "[FULL-AUTO] ARMED" in capsys.readouterr().out
    assert (
        fam.main(["status", "--root", root_arg, "--epic", "alpha-core", "--json"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["armed_for_epic"] is True

    # log-decision via file and bind-sha in-process
    payload_file = tmp_path / "dec.json"
    payload_file.write_text(
        json.dumps(_valid_decision_payload(contract_gap_note="RFC-009: add header")),
        encoding="utf-8",
    )
    assert (
        fam.main(
            [
                "log-decision",
                "--root",
                root_arg,
                "--epic",
                "alpha-core",
                "--from-json",
                str(payload_file),
            ]
        )
        == 0
    )
    logged = json.loads(capsys.readouterr().out)
    assert logged["decision_id"] == "FAD-01"

    assert (
        fam.main(
            [
                "bind-sha",
                "--root",
                root_arg,
                "--epic",
                "alpha-core",
                "--decision-id",
                "FAD-01",
                "--commit-sha",
                "feedface",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["applied_commit_sha"] == "feedface"

    # render-report with decisions
    assert fam.main(["render-report", "--root", root_arg, "--epics", "alpha-core"]) == 0
    rep_out = capsys.readouterr().out
    assert "FAD-01" in rep_out and "feedface" in rep_out and "RFC-009" in rep_out

    # complete-epic auto-disarms single-epic queue
    assert fam.main(["complete-epic", "--root", root_arg, "--epic", "alpha-core"]) == 0
    comp_out = json.loads(capsys.readouterr().out)
    assert comp_out["armed"] is False and comp_out["disarmed_reason"] == "gate5_reached"

    # off human and --json
    assert fam.main(["off", "--root", root_arg, "--reason", "done-check"]) == 0
    assert "DISARMED" in capsys.readouterr().out
    assert fam.main(["off", "--root", root_arg, "--reason", "done-json", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["disarmed_reason"] == "done-json"

    # Error guards return exit 2 cleanly via CLI and raise ValueError/TypeError via API
    assert fam.main(["on", "--root", root_arg]) == 2
    capsys.readouterr()
    assert (
        fam.main(
            [
                "bind-sha",
                "--root",
                root_arg,
                "--epic",
                "alpha-core",
                "--decision-id",
                "FAD-99",
                "--commit-sha",
                "abc",
            ]
        )
        == 2
    )
    capsys.readouterr()

    with pytest.raises(ValueError):
        fam.arm_full_auto(repo, epics=["alpha-core"], ttl_hours=0)
    with pytest.raises(ValueError):
        fam.arm_full_auto(repo, epics=["alpha-core"], base_branch="   ")
    with pytest.raises(ValueError):
        fam.complete_epic(repo, "alpha-core", stacked_child="beta", stacked_base=None)
    with pytest.raises(ValueError):
        fam.complete_epic(repo, "not-in-targets")
    with pytest.raises(ValueError):
        fam.bind_decision_sha(repo, "missing-epic", "FAD-01", "abc")
    with pytest.raises(ValueError):
        fam.record_pivot_attempt(repo, "   ")
    with pytest.raises(TypeError):
        fam.log_decision(repo, "alpha-core", "not-a-dict")

    # Stacked base error guards
    assert fam.resolve_stacked_base_for_epic(repo, "", ["main"])[0] is None
    assert fam.resolve_stacked_base_for_epic(repo, "child", [])[0] is None
    assert (
        fam.resolve_stacked_base_for_epic(repo, "child", ["no-such-branch"])[0] is None
    )

    # Reentrant in-process lock and corrupt JSON state fail-closed
    with fam._full_auto_lock(repo), fam._full_auto_lock(repo):
        pass
    (repo / ".devtool" / "state" / "full_auto_mode.json").write_text(
        "{corrupt json", encoding="utf-8"
    )
    assert fam.is_full_auto_armed(repo, "alpha-core") is False
    assert fam.read_full_auto_state(repo) == {}


def test_rearm_same_targets_preserves_completed_epics_and_caps_while_new_targets_reset(
    tmp_path: Path,
) -> None:
    """Re-arming the same unfinished targets preserves completed_epics, stacked_bases, pivot_counts, arbiter_extra_round_used, and base_branch."""
    fam = _load_full_auto()
    repo = tmp_path / "repo_rearm"
    _init_git_repo(repo, branch="main")

    t0 = datetime(2026, 12, 8, 0, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 8, 2, 0, 0, tzinfo=timezone.utc)
    t_exp = datetime(2026, 12, 8, 5, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 8, 6, 0, 0, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 8, 7, 0, 0, tzinfo=timezone.utc)
    t4 = datetime(2026, 12, 8, 8, 0, 0, tzinfo=timezone.utc)

    initial = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "album-playback"],
        base_branch="main",
        ttl_hours=4.0,
        now_utc=t0,
    )
    fam.complete_epic(
        repo,
        "playlist-core",
        stacked_child="album-playback",
        stacked_base="epic/playlist-core",
        now_utc=t1,
    )
    assert fam.record_pivot_attempt(repo, "src/a.py::fn") == (True, 1)
    assert fam.consume_arbiter_extra_round(repo, "album-playback") is True

    # 1. TTL expiry -> re-arm same targets (omitting base_branch preserves existing base_branch="main")
    halted, _ = fam.enforce_ttl_or_halt(repo, "album-playback", now_utc=t_exp)
    assert halted is True
    rearmed_ttl = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "album-playback"],
        ttl_hours=8.0,
        now_utc=t2,
    )
    assert rearmed_ttl["armed"] is True
    assert rearmed_ttl["disarmed_reason"] is None
    assert rearmed_ttl["disarmed_at"] is None
    assert rearmed_ttl["armed_at"] == initial["armed_at"]
    assert rearmed_ttl["expires_at"] == "2026-12-08T14:00:00Z"
    assert rearmed_ttl["base_branch"] == "main"
    assert rearmed_ttl["completed_epics"] == ["playlist-core"]
    assert rearmed_ttl["stacked_bases"] == {"album-playback": "epic/playlist-core"}
    assert rearmed_ttl["pivot_counts"] == {"src/a.py::fn": 1}
    assert rearmed_ttl["arbiter_extra_round_used"] == {"album-playback": True}

    # 2. Manual off -> re-arm same targets preserves progress and caps
    fam.disarm_full_auto(repo, reason="manual_off", now_utc=t2)
    rearmed_off = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "album-playback"],
        ttl_hours=6.0,
        now_utc=t3,
    )
    assert rearmed_off["armed"] is True
    assert rearmed_off["disarmed_reason"] is None
    assert rearmed_off["completed_epics"] == ["playlist-core"]
    assert rearmed_off["stacked_bases"] == {"album-playback": "epic/playlist-core"}
    assert rearmed_off["pivot_counts"] == {"src/a.py::fn": 1}
    assert rearmed_off["arbiter_extra_round_used"] == {"album-playback": True}
    assert rearmed_off["expires_at"] == "2026-12-08T13:00:00Z"

    # 3. In-place re-arm while still armed refreshes expires_at without wiping caps
    rearmed_inplace = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "album-playback"],
        ttl_hours=12.0,
        now_utc=t4,
    )
    assert rearmed_inplace["completed_epics"] == ["playlist-core"]
    assert rearmed_inplace["pivot_counts"] == {"src/a.py::fn": 1}
    assert rearmed_inplace["arbiter_extra_round_used"] == {"album-playback": True}
    assert rearmed_inplace["expires_at"] == "2026-12-08T20:00:00Z"

    # 4. Completing the queue (gate5_reached) -> re-arming the same targets starts fresh!
    fam.complete_epic(repo, "album-playback", now_utc=t4)
    after_gate5 = fam.read_full_auto_state(repo)
    assert after_gate5["disarmed_reason"] == "gate5_reached"

    fresh_after_gate5 = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "album-playback"],
        ttl_hours=12.0,
        now_utc=t4,
    )
    assert fresh_after_gate5["completed_epics"] == []
    assert fresh_after_gate5["stacked_bases"] == {}
    assert fresh_after_gate5["pivot_counts"] == {}
    assert fresh_after_gate5["arbiter_extra_round_used"] == {}
    assert fresh_after_gate5["base_branch"] == fam.DEFAULT_BASE_BRANCH

    # 5. Arming a different target list while unfinished starts fresh!
    fam.complete_epic(repo, "playlist-core", now_utc=t4)
    assert fam.record_pivot_attempt(repo, "src/a.py::fn") == (True, 1)
    assert fam.consume_arbiter_extra_round(repo, "album-playback") is True

    different_targets = fam.arm_full_auto(
        repo,
        epics=["playlist-core", "new-target"],
        base_branch="release",
        ttl_hours=12.0,
        now_utc=t4,
    )
    assert different_targets["completed_epics"] == []
    assert different_targets["stacked_bases"] == {}
    assert different_targets["pivot_counts"] == {}
    assert different_targets["arbiter_extra_round_used"] == {}
    assert different_targets["base_branch"] == "release"


def test_strip_trailing_line_spans_direct_and_embedded_forms() -> None:
    """Direct _strip_trailing_line_spans strips parentheticals, comma lists, and bare lines while keeping route parens."""
    fam = _load_full_auto()
    assert fam._strip_trailing_line_spans("src/a.py:142 (reduce_queue)") == "src/a.py"
    assert fam._strip_trailing_line_spans("src/a.py:142-150, 160") == "src/a.py"
    assert fam._strip_trailing_line_spans("src/a.py lines 10-20") == "src/a.py"
    assert (
        fam._strip_trailing_line_spans("app/(marketing)/page.tsx:42")
        == "app/(marketing)/page.tsx"
    )


def test_complete_epic_refuses_when_disarmed_preserving_halt_reason(
    tmp_path: Path,
) -> None:
    """complete_epic and CLI complete-epic refuse disarmed state without modifying completed_epics or disarmed_reason."""
    fam = _load_full_auto()

    # Case 1: TTL_EXPIRED disarm via enforce_ttl_or_halt
    repo_ttl = tmp_path / "repo_ttl_disarmed"
    _init_git_repo(repo_ttl, branch="main")
    t0 = datetime(2026, 12, 8, 0, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 8, 1, 0, 0, tzinfo=timezone.utc)
    t_exp = datetime(2026, 12, 8, 5, 0, 0, tzinfo=timezone.utc)
    fam.arm_full_auto(
        repo_ttl,
        epics=["playlist-core", "album-playback"],
        base_branch="main",
        ttl_hours=4.0,
        now_utc=t0,
    )
    fam.complete_epic(repo_ttl, "playlist-core", now_utc=t1)
    halted, _ = fam.enforce_ttl_or_halt(repo_ttl, "album-playback", now_utc=t_exp)
    assert halted is True

    with pytest.raises(ValueError, match="not armed"):
        fam.complete_epic(repo_ttl, "album-playback", now_utc=t_exp)

    cli_ttl = _run_d3nexus(
        repo_ttl, "full-auto", "complete-epic", "--epic", "album-playback"
    )
    assert cli_ttl.returncode == 2
    assert "not armed" in cli_ttl.stderr

    ttl_state = fam.read_full_auto_state(repo_ttl)
    assert ttl_state["armed"] is False
    assert ttl_state["disarmed_reason"] == "TTL_EXPIRED"
    assert ttl_state["completed_epics"] == ["playlist-core"]

    # Case 2: Hard-halt disarm (TIER1_CRITICAL_CONFLICT)
    repo_halt = tmp_path / "repo_hard_halt_disarmed"
    _init_git_repo(repo_halt, branch="main")
    fam.arm_full_auto(
        repo_halt,
        epics=["playlist-core", "album-playback"],
        base_branch="main",
        ttl_hours=12.0,
        now_utc=t0,
    )
    fam.complete_epic(repo_halt, "playlist-core", now_utc=t1)
    fam.disarm_full_auto(repo_halt, reason="TIER1_CRITICAL_CONFLICT", now_utc=t1)

    with pytest.raises(ValueError, match="not armed"):
        fam.complete_epic(repo_halt, "album-playback", now_utc=t1)

    cli_halt = _run_d3nexus(
        repo_halt, "full-auto", "complete-epic", "--epic", "album-playback"
    )
    assert cli_halt.returncode == 2
    assert "not armed" in cli_halt.stderr

    halt_state = fam.read_full_auto_state(repo_halt)
    assert halt_state["armed"] is False
    assert halt_state["disarmed_reason"] == "TIER1_CRITICAL_CONFLICT"
    assert halt_state["completed_epics"] == ["playlist-core"]

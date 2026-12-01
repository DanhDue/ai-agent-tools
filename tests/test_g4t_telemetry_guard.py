"""Tests for the harness telemetry guard and quality run retention in the state envelope.

Covers BDD Scenarios:
- G4T-HP-02: State writes that target the kit's own checkout are dropped while a test harness is active
- G4T-HP-03: State writes for any other repository are unaffected by the harness guard
- G4T-EC-03: The harness guard keys on both harness variables and is off without them
- G4T-ST-02: Finished quality runs older than the retention window are pruned on write
- G4T-FR-01: The harness guard covers a linked worktree of the kit
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ENVELOPE_SCRIPT = REPO_ROOT / "scripts" / "_state_envelope.py"


@pytest.fixture
def envelope() -> ModuleType:
    """Load the envelope by path under a private name so patches cannot leak to other suites."""
    spec = importlib.util.spec_from_file_location(
        "_g4t_state_envelope", ENVELOPE_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_repo(path: Path) -> Path:
    """Create a git repository with one commit at path and return it."""
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "README.md").write_text("fixture\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "Initial fixture")
    return path


def _add_worktree(repo: Path, path: Path, branch: str) -> Path:
    _git(repo, "worktree", "add", "-q", str(path), "-b", branch, "main")
    return path


def _devtool_files(root: Path) -> list[str]:
    devtool = root / ".devtool"
    if not devtool.exists():
        return []
    return sorted(p.relative_to(devtool).as_posix() for p in devtool.rglob("*"))


def _seed(root: Path, relative: str, content: str) -> Path:
    path = root / ".devtool" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _iso(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) - delta).isoformat(timespec="seconds")


def _read_runs(root: Path) -> dict[str, Any]:
    state = json.loads(
        (root / ".devtool" / "state" / "quality_active.json").read_text(
            encoding="utf-8"
        )
    )
    runs: dict[str, Any] = state["runs"]
    return runs


def test_g4t_hp_02_harness_writes_to_kit_checkout_are_dropped(
    envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[G4T-HP-02] State writes that target the kit's own checkout are dropped under a harness."""
    kit = _init_repo(tmp_path / "kit")
    state_file = _seed(kit, "state/quality_active.json", '{"generation": 7}\n')
    log_file = _seed(kit, "logs/events_demo.jsonl", '{"ts":"x"}\n')
    before = (
        state_file.read_bytes(),
        log_file.read_bytes(),
        _devtool_files(kit),
    )
    monkeypatch.setattr(envelope, "KIT_ROOT", kit)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "g4t::hp_02 (call)")

    envelope.update_quality_run(
        kit, "run-1", epic_slug="demo", profile="epic", status="passed"
    )
    envelope.update_epic_heartbeat(
        kit, "demo", stage="Stage 3", sub_step="quality_check"
    )

    assert (
        state_file.read_bytes(),
        log_file.read_bytes(),
        _devtool_files(kit),
    ) == before


class TestTelemetryGuard_Integration:
    """Tier C1 scenarios of the harness telemetry guard; the class name is the runner provenance."""

    test_g4t_hp_02_harness_writes_to_kit_checkout_are_dropped = staticmethod(
        test_g4t_hp_02_harness_writes_to_kit_checkout_are_dropped
    )

    def test_g4t_hp_03_writes_for_other_repository_are_unaffected(
        self, envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-HP-03] State writes for any other repository are unaffected by the harness guard."""
        kit = _init_repo(tmp_path / "kit")
        consumer = _init_repo(tmp_path / "consumer")
        monkeypatch.setattr(envelope, "KIT_ROOT", kit)
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "g4t::hp_03 (call)")

        envelope.update_quality_run(
            consumer, "run-1", epic_slug="demo", profile="epic", status="passed"
        )
        envelope.update_epic_heartbeat(consumer, "demo", stage="Stage 3")

        assert _read_runs(consumer)["run-1"]["status"] == "passed"
        log_path = consumer / ".devtool" / "logs" / "events_demo.jsonl"
        assert len(log_path.read_text(encoding="utf-8").splitlines()) >= 1
        assert _devtool_files(kit) == []

    def test_g4t_hp_03_repeat_writes_cost_no_extra_git_lookups_under_a_harness(
        self, envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-HP-03] Once warm, a write to another repository spawns no git the harness guard adds."""
        kit = _init_repo(tmp_path / "kit")
        consumer = _init_repo(tmp_path / "consumer")
        monkeypatch.setattr(envelope, "KIT_ROOT", kit)
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)
        lookups: list[tuple[str, ...]] = []
        run_git = envelope._run_git

        def counting_run_git(cwd: Path, *args: str) -> str | None:
            lookups.append(args)
            return run_git(cwd, *args)

        monkeypatch.setattr(envelope, "_run_git", counting_run_git)

        def lookups_of_a_repeat_write() -> int:
            for _ in range(2):
                lookups.clear()
                envelope.update_quality_run(
                    consumer,
                    "run-1",
                    epic_slug="demo",
                    profile="epic",
                    status="running",
                )
            return len(lookups)

        outside_a_harness = lookups_of_a_repeat_write()
        monkeypatch.setenv("VERIFY_SH_ACTIVE", "1")

        assert lookups_of_a_repeat_write() == outside_a_harness

    def test_g4t_ec_03_guard_keys_on_both_harness_variables(
        self, envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-EC-03] The harness guard keys on both harness variables and is off without them."""
        kit = _init_repo(tmp_path / "kit")
        monkeypatch.setattr(envelope, "KIT_ROOT", kit)

        monkeypatch.setenv("VERIFY_SH_ACTIVE", "1")
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        envelope.update_quality_run(kit, "run-a", status="passed")
        assert not (kit / ".devtool").exists()

        monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)
        envelope.update_quality_run(kit, "run-b", status="passed")
        runs = _read_runs(kit)
        assert "run-b" in runs
        assert "run-a" not in runs

    def test_g4t_ec_03_predicate_requires_a_harness_variable_and_a_kit_repository(
        self, envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-EC-03] The predicate reads the injected env and denies foreign or unanchored paths."""
        kit = _init_repo(tmp_path / "kit")
        consumer = _init_repo(tmp_path / "consumer")
        monkeypatch.setattr(envelope, "KIT_ROOT", kit)
        suppressed = envelope.is_kit_telemetry_suppressed
        kit_devtool = kit / ".devtool"

        assert suppressed(kit_devtool, {"VERIFY_SH_ACTIVE": "1"})
        assert suppressed(kit_devtool, {"PYTEST_CURRENT_TEST": "t (call)"})
        assert not suppressed(kit_devtool, {"VERIFY_SH_ACTIVE": "0"})
        assert not suppressed(kit_devtool, {"PYTEST_CURRENT_TEST": ""})
        assert not suppressed(kit_devtool, {})
        assert not suppressed(consumer / ".devtool", {"VERIFY_SH_ACTIVE": "1"})
        assert not suppressed(
            tmp_path / "outside" / ".devtool", {"VERIFY_SH_ACTIVE": "1"}
        )

        monkeypatch.setenv("PYTEST_CURRENT_TEST", "t (call)")
        assert suppressed(kit_devtool)

        with monkeypatch.context() as unanchored:
            unanchored.setattr(envelope, "_existing_anchor", lambda _path: None)
            assert not suppressed(kit / "nested" / ".devtool")

        plain = tmp_path / "plain"
        plain.mkdir()
        monkeypatch.setattr(envelope, "KIT_ROOT", plain)
        assert not suppressed(kit / "nested" / ".devtool")
        assert suppressed(plain / ".devtool")

    def test_g4t_st_02_finished_runs_past_retention_are_pruned(
        self, envelope: ModuleType, tmp_path: Path
    ) -> None:
        """[G4T-ST-02] Finished quality runs older than the retention window are pruned on write."""
        repo = _init_repo(tmp_path / "repo")
        runs = {
            "old": {"status": "passed", "finished_at": _iso(timedelta(days=15))},
            "recent": {"status": "failed", "finished_at": _iso(timedelta(days=13))},
            "live": {
                "status": "running",
                "pid": os.getpid(),
                "updated_at": _iso(timedelta(0)),
            },
        }
        _seed(
            repo,
            "state/quality_active.json",
            json.dumps({"schema_version": 1, "generation": 3, "runs": runs}),
        )

        def _add_new(state: dict[str, Any]) -> None:
            state["runs"]["new"] = {
                "status": "passed",
                "finished_at": _iso(timedelta(0)),
            }

        envelope.run_state_transaction(repo, "quality_active.json", _add_new)
        assert sorted(_read_runs(repo)) == ["live", "new", "recent"]

        def _readd_old(state: dict[str, Any]) -> None:
            state["runs"]["old"] = {
                "status": "passed",
                "finished_at": _iso(timedelta(days=15)),
            }

        envelope.run_state_transaction(repo, "quality_active.json", _readd_old)
        assert sorted(_read_runs(repo)) == ["live", "new", "old", "recent"]

    def test_g4t_st_02_retention_keeps_unprunable_and_changed_entries(
        self, envelope: ModuleType, tmp_path: Path
    ) -> None:
        """[G4T-ST-02] Entries that are non-terminal, undated, malformed or touched by the write stay."""
        repo = _init_repo(tmp_path / "repo")
        stale = _iso(timedelta(days=30))
        runs = {
            "aged-updated-at": {"status": "stale", "updated_at": stale},
            "aged-revived": {"status": "aborted", "finished_at": stale},
            "aged-running": {"status": "running", "finished_at": stale},
            "undated": {"status": "failed"},
            "unparseable": {"status": "failed", "finished_at": "not-a-date"},
            "unhashable-status": {"status": ["passed"], "finished_at": stale},
            "not-a-dict": "legacy",
        }
        _seed(
            repo,
            "state/quality_active.json",
            json.dumps({"schema_version": 1, "generation": 1, "runs": runs}),
        )

        def _revive(state: dict[str, Any]) -> None:
            state["runs"]["aged-revived"]["status"] = "failed"

        envelope.run_state_transaction(repo, "quality_active.json", _revive)

        assert sorted(_read_runs(repo)) == [
            "aged-revived",
            "aged-running",
            "not-a-dict",
            "undated",
            "unhashable-status",
            "unparseable",
        ]

    def test_g4t_st_02_retention_only_applies_to_quality_state(
        self, envelope: ModuleType, tmp_path: Path
    ) -> None:
        """[G4T-ST-02] Other state files and a non-mapping runs value are never pruned."""
        repo = _init_repo(tmp_path / "repo")
        old = {"status": "passed", "finished_at": _iso(timedelta(days=40))}
        _seed(
            repo,
            "state/other.json",
            json.dumps({"schema_version": 1, "generation": 1, "runs": {"old": old}}),
        )
        _seed(
            repo,
            "state/quality_active.json",
            json.dumps({"schema_version": 1, "generation": 1, "runs": ["legacy"]}),
        )

        envelope.run_state_transaction(repo, "other.json", lambda state: None)
        envelope.run_state_transaction(repo, "quality_active.json", lambda state: None)

        other = json.loads(
            (repo / ".devtool" / "state" / "other.json").read_text(encoding="utf-8")
        )
        assert other["runs"] == {"old": old}
        assert _read_runs(repo) == ["legacy"]

    def test_g4t_fr_01_guard_covers_linked_worktrees_of_the_kit(
        self, envelope: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """[G4T-FR-01] The harness guard covers a linked worktree of the kit and its siblings."""
        kit = _init_repo(tmp_path / "kit")
        worktree = _add_worktree(kit, tmp_path / "wt", "epic/wt")
        sibling = _add_worktree(kit, tmp_path / "sibling", "epic/sibling")
        sibling_state = _seed(
            sibling, "state/quality_active.json", '{"generation": 4}\n'
        )
        sibling_before = sibling_state.read_bytes()
        monkeypatch.setattr(envelope, "KIT_ROOT", worktree)
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "g4t::fr_01 (call)")

        envelope.update_quality_run(worktree, "run-1", status="passed")
        envelope.update_epic_heartbeat(worktree, "demo", stage="Stage 3")

        assert not (kit / ".devtool").exists()
        assert not (worktree / ".devtool").exists()
        assert sibling_state.read_bytes() == sibling_before
        assert _devtool_files(sibling) == ["state", "state/quality_active.json"]

"""Tier C tests of retired `run_external_review.py run --kind critic --target design` and `critic-decision`.

Under ADR 0002 (`merged_red_team_review_consolidation`), standalone design critic execution
(`run --kind critic --target design`, `critic-eligibility`, and `critic-decision`) is retired
(exits 2 with migration guidance, calls zero providers, and writes zero `critic_design.json`
files), while `review-report` / `critic-report` continues rendering pre-existing historical
`critic_design.json` records (including historical overrules) in read-only mode.

Covers BDD scenarios (updated for ADR 0002 retirement):
- DTRP-ST-04: Retired `run --kind critic --target design` exits 2 without modifying Full Auto state or calling providers
- DTRP-ST-06: Retired `critic-decision` exits 2 without modifying `critic_design.json`; `review-report` still renders historical overrules
- DTRP-AR-03: Retired design critic & `critic-eligibility` exit 2 without calling providers
- DTRP-AR-04: Retired design critic exits 2 and writes no ledger or pending decision
- DTRP-AR-08: Retired design critic & `critic-eligibility` exit 2 without touching agy pool leases
- DTRP-AR-09: Retired design critic & `critic-eligibility` exit 2 without mutating disabled pool leases
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import dtrp_support as ds
import pytest
import vint_support

RECORD_PATH = f"{ds.EPIC_PATH}/critic_design.json"
OBJECTION = "two services own the same table"
OVERRULE = "Proceed: the table split is planned in the next epic"
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]
BUCKETS = ("gemini5h", "geminiWeekly", "argonWeekly", "claude5h")
SUFFICIENT = {"status": "ACTIVE", **{name: {"fraction": 0.9} for name in BUCKETS}}
DEPLETED = {"status": "ACTIVE", **{name: {"fraction": 0.01} for name in BUCKETS}}
RETIRED_MARKER = "retired under ADR 0002"
StubFactory = Callable[..., ds.StubProvider]


def rer() -> ModuleType:
    """`run_external_review.py`, imported in the test body so a missing symbol fails the test."""
    return vint_support.load_script_module("run_external_review")


def write_settings(
    tmp_path: Path,
    *,
    priority: Sequence[str] = REVIEW_PRIORITY,
    critic_priority: Sequence[str] | None = None,
) -> None:
    """The review settings of the BDD suite, as the global persona layer inside `tmp_path`."""
    review: dict[str, Any] = {"provider_priority": list(priority)}
    if critic_priority is not None:
        review["critic_priority"] = list(critic_priority)
    path = tmp_path / "home" / ".d3nexus" / "personas.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"schema_version": 1, "review": review}), encoding="utf-8"
    )


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every configuration read inside `tmp_path` and start with the review settings."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in (*vint_support.AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    write_settings(tmp_path)
    yield


@pytest.fixture
def make_stub() -> Iterator[StubFactory]:
    """A factory of stub providers; every one it made is uninstalled when the test ends."""
    with contextlib.ExitStack() as stack:
        yield lambda **options: stack.enter_context(ds.StubProvider(rer(), **options))


@contextlib.contextmanager
def agy_pool(
    tmp_path: Path,
    entries: Sequence[Mapping[str, Any]],
    quotas: Mapping[str, Mapping[str, Any]],
) -> Iterator[Path]:
    """The pool file of the fixture home, served by the real pool module; yields the leases file."""
    home = tmp_path / "home" / ".d3nexus"
    home.mkdir(parents=True, exist_ok=True)
    config = {"schema_version": 1, "pool": list(entries)}
    (home / "agy_profiles.json").write_text(json.dumps(config), encoding="utf-8")

    def fetch(cli: str, profile: str | None = None) -> dict[str, Any]:
        return dict(quotas.get(profile or "", {})) if cli == "agy" else {}

    module = rer()
    hooks = {
        "_pool_override": module._load_pool_module(),
        "_quota_fetcher_override": fetch,
        "_resident_probe_override": lambda profile: False,
    }
    with contextlib.ExitStack() as stack:
        for name, hook in hooks.items():
            stack.enter_context(mock.patch.object(module, name, hook))
        yield home / "agy_profile_leases.json"


def design_repo(tmp_path: Path) -> Path:
    """The fixture repository with a valid feature HLD and no task file."""
    return ds.make_design_repo(tmp_path, tasks={})


def run_design(repo: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    """`run_external_review.py run --kind critic --target design` for the fixture epic, in `repo`."""
    monkeypatch.chdir(repo)
    return rer().main(
        [
            "run",
            "--kind",
            "critic",
            "--target",
            "design",
            "--epic-dir",
            ds.EPIC,
            "--base",
            "main",
            *args,
        ]
    )


def run_command(repo: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    """Any other `run_external_review.py` command, in `repo`."""
    monkeypatch.chdir(repo)
    return rer().main(list(args))


def stdout_lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return capsys.readouterr().out.splitlines()


def test_dtrp_st_04_a_design_oppose_under_full_auto_mode_disarms_and_stops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] Retired `run --kind critic --target design` exits 2 without calling providers or disarming Full Auto."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 2
    assert RETIRED_MARKER in captured.err
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()
    assert ds.full_auto_state(repo)["armed"] is True
    assert ds.pending_decision(repo) is None


def test_dtrp_st_06_an_overruled_oppose_does_not_halt_a_re_armed_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-06] [Tier C - Integration] Retired `critic-decision` exits 2 while `review-report`/`critic-report` still renders historical overrules."""
    repo = design_repo(tmp_path)
    ds.commit_critic_record(repo, target="design", position="oppose")
    record = json.loads((repo / RECORD_PATH).read_text(encoding="utf-8"))
    record["overrule"] = {
        "words": OVERRULE,
        "design_sha": record["design_sha"],
        "recorded_at": "2026-12-16T00:00:00Z",
    }
    (repo / RECORD_PATH).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    vint_support.git(repo, "add", RECORD_PATH)
    vint_support.git(repo, "commit", "-q", "-m", "[DEMO] Historical design overrule")
    before = (repo / RECORD_PATH).read_bytes()
    stub = make_stub()

    code = run_command(
        repo,
        monkeypatch,
        "critic-decision",
        "--epic-dir",
        ds.EPIC,
        "--decision",
        OVERRULE,
    )
    captured = capsys.readouterr()
    assert code == 2
    assert RETIRED_MARKER in captured.err
    assert (repo / RECORD_PATH).read_bytes() == before
    assert stub.calls == []

    for report_cmd in ("review-report", "critic-report"):
        rc = run_command(
            repo, monkeypatch, report_cmd, "--epic-dir", ds.EPIC, "--base", "main"
        )
        assert rc == 0
        lines = [
            line for line in stdout_lines(capsys) if "overruled by Role 1.0" in line
        ]
        assert len(lines) == 1
        assert OVERRULE in lines[0]


def test_an_overrule_given_for_another_design_does_not_continue_an_armed_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `critic-decision` and `run --kind critic --target design` exit 2 without touching files."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)

    code_dec = run_command(
        repo,
        monkeypatch,
        "critic-decision",
        "--epic-dir",
        ds.EPIC,
        "--decision",
        OVERRULE,
    )
    assert code_dec == 2
    assert RETIRED_MARKER in capsys.readouterr().err

    code_run = run_design(repo, monkeypatch, "--auto-quota")
    assert code_run == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()


def test_critic_decision_on_a_record_of_an_earlier_design_prints_a_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `critic-decision` exits 2 without modifying an earlier historical record."""
    repo = design_repo(tmp_path)
    ds.commit_critic_record(repo, target="design", position="oppose")
    before = (repo / RECORD_PATH).read_bytes()
    stub = make_stub()

    code = run_command(
        repo,
        monkeypatch,
        "critic-decision",
        "--epic-dir",
        ds.EPIC,
        "--decision",
        OVERRULE,
    )

    captured = capsys.readouterr()
    assert code == 2
    assert RETIRED_MARKER in captured.err
    assert (repo / RECORD_PATH).read_bytes() == before
    assert stub.calls == []


def test_dtrp_st_06_a_new_provider_call_replaces_the_record_and_with_it_the_overrule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-06] [Tier C - Integration] Retired `run --kind critic --target design --force` exits 2 without touching records."""
    repo = design_repo(tmp_path)
    ds.commit_critic_record(repo, target="design", position="oppose")
    before = (repo / RECORD_PATH).read_bytes()
    stub = make_stub(position="oppose", objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota", "--force")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert (repo / RECORD_PATH).read_bytes() == before


@pytest.mark.parametrize(
    ("position", "words"),
    [
        pytest.param(None, OVERRULE, id="no-record"),
        pytest.param("concerns", OVERRULE, id="position-concerns"),
        pytest.param("no-objection", OVERRULE, id="position-no-objection"),
        pytest.param("oppose", "", id="empty-words"),
        pytest.param("oppose", " \t\n", id="blank-words"),
    ],
)
def test_dtrp_st_06_critic_decision_refuses_what_it_cannot_overrule_and_writes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    position: str | None,
    words: str,
) -> None:
    """[DTRP-ST-06] [Tier C - Integration] Retired `critic-decision` exits 2 and writes nothing in all cases."""
    repo = design_repo(tmp_path)
    if position is not None:
        ds.commit_critic_record(repo, target="design", position=position)
    before = (repo / RECORD_PATH).read_bytes() if position is not None else None

    code = run_command(
        repo,
        monkeypatch,
        "critic-decision",
        "--epic-dir",
        ds.EPIC,
        "--decision",
        words,
    )

    captured = capsys.readouterr()
    assert code == 2
    assert RETIRED_MARKER in captured.err
    if before is None:
        assert not (repo / RECORD_PATH).exists()
    else:
        assert (repo / RECORD_PATH).read_bytes() == before


def test_dtrp_ar_03_the_design_pass_leaves_the_first_review_provider_alone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-03] [Tier C - Integration] Retired `run --kind critic --target design` exits 2 without calling any provider."""
    repo = design_repo(tmp_path)
    stub = make_stub()

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()


def test_dtrp_ar_03_an_explicit_critic_priority_is_followed_without_an_exclusion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-03] [Tier C - Integration] Retired `critic-eligibility --target design` and design critic exit 2 without reading quota."""
    write_settings(
        tmp_path, priority=["codex", "claude", "kiro"], critic_priority=["codex"]
    )
    repo = design_repo(tmp_path)
    stub = make_stub()
    eligibility = ["critic-eligibility", "--epic-dir", ds.EPIC, "--target", "design"]

    assert run_command(repo, monkeypatch, *eligibility) == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.quota_reads == []

    code = run_design(repo, monkeypatch, "--auto-quota")
    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.quota_reads == []
    assert stub.calls == []


def test_dtrp_ar_04_a_design_pass_run_by_hand_halts_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-04] [Tier C - Integration] Retired `run --kind critic --target design` exits 2 and writes no ledger or pending decision."""
    repo = design_repo(tmp_path)
    stub = make_stub(position="oppose", objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()
    assert not (repo / ds.STATE_PATH / f"full_auto_decisions.{ds.EPIC}.jsonl").exists()
    assert ds.decision_ledger(repo) == []
    assert ds.pending_decision(repo) is None


@pytest.mark.parametrize("position", ["no-objection", "concerns", "oppose"])
def test_dtrp_st_04_an_armed_pass_without_an_oppose_keeps_its_exit_code_and_stays_armed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    position: str,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] Retired design critic exits 2 and leaves armed Full Auto state untouched."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position=position, objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert ds.decision_ledger(repo) == []
    assert ds.full_auto_state(repo)["armed"] is True
    assert ds.pending_decision(repo) is None


def test_dtrp_st_04_a_record_of_an_earlier_design_is_not_the_outcome_of_this_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] Retired design critic exits 2 without writing ledger entries even with a stale record."""
    write_settings(tmp_path, priority=["claude", "kiro"])
    repo = design_repo(tmp_path)
    ds.commit_critic_record(repo, target="design", position="oppose")
    ds.arm_full_auto(repo)
    stub = make_stub()

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert ds.decision_ledger(repo) == []
    assert ds.full_auto_state(repo)["armed"] is True


def test_dtrp_st_04_a_critic_that_modifies_the_tree_applies_no_outcome_under_full_auto_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] Retired design critic exits 2 before launching any callback."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)

    def append_line(cwd: Path) -> None:
        with (cwd / "README.md").open("a", encoding="utf-8") as handle:
            handle.write("# added by the critic\n")

    stub.callbacks["codex"] = append_line

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()
    assert ds.decision_ledger(repo) == []
    assert ds.full_auto_state(repo)["armed"] is True
    assert ds.pending_decision(repo) is None


def test_dtrp_ar_08_the_exclusion_follows_the_agy_pool_not_the_host_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-08] [Tier C - Integration] Retired design critic and `critic-eligibility` exit 2 without touching agy pool leases."""
    monkeypatch.setenv("AGY_PROFILE", "hostP")
    repo = design_repo(tmp_path)
    stub = make_stub()
    pool = [{"profile": "poolA", "priority": 1, "max_concurrent": 1}]
    quotas = {"hostP": DEPLETED, "poolA": SUFFICIENT}

    with agy_pool(tmp_path, pool, quotas) as leases:
        assert run_design(repo, monkeypatch, "--auto-quota") == 2
        assert RETIRED_MARKER in capsys.readouterr().err
        assert stub.calls == []
        assert not leases.exists()
        eligibility = [
            "critic-eligibility",
            "--epic-dir",
            ds.EPIC,
            "--target",
            "design",
        ]
        assert run_command(repo, monkeypatch, *eligibility) == 2
        assert RETIRED_MARKER in capsys.readouterr().err
        assert not leases.exists()


def test_dtrp_ar_09_a_disabled_pool_profile_does_not_make_agy_the_first_review_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-09] [Tier C - Integration] Retired design critic and `critic-eligibility` exit 2 without mutating disabled pool leases."""
    repo = design_repo(tmp_path)
    stub = make_stub()
    pool = [{"profile": "poolA", "priority": 1, "max_concurrent": 0}]

    with agy_pool(tmp_path, pool, {"poolA": SUFFICIENT}) as leases:
        stale = {
            "owner_id": "stale-owner",
            "host": "elsewhere",
            "pid": 1,
            "heartbeat_at": "2000-01-01T00:00:00Z",
        }
        leases.write_text(
            json.dumps(
                {"schema_version": 1, "profiles": {"poolA": {"leases": [stale]}}}
            ),
            encoding="utf-8",
        )
        before = leases.read_bytes()
        eligibility = [
            "critic-eligibility",
            "--epic-dir",
            ds.EPIC,
            "--target",
            "design",
        ]

        assert run_command(repo, monkeypatch, *eligibility) == 2
        assert RETIRED_MARKER in capsys.readouterr().err
        assert leases.read_bytes() == before
        assert run_design(repo, monkeypatch, "--auto-quota") == 2
        assert RETIRED_MARKER in capsys.readouterr().err
        assert leases.read_bytes() == before

    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()


def test_a_quota_read_that_raises_does_not_make_that_provider_the_first_review_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `critic-eligibility --target design` exits 2 before reading quota."""
    write_settings(tmp_path, priority=["codex", "claude", "kiro"])
    repo = design_repo(tmp_path)
    stub = make_stub()

    def fetch(cli: str, profile: str | None = None) -> dict[str, Any]:
        raise AssertionError(
            "quota fetcher must not run for retired critic-eligibility"
        )

    with mock.patch.object(rer(), "_quota_fetcher_override", fetch):
        code = run_command(
            repo,
            monkeypatch,
            "critic-eligibility",
            "--epic-dir",
            ds.EPIC,
            "--target",
            "design",
        )

    assert code == 2
    assert RETIRED_MARKER in capsys.readouterr().err
    assert stub.calls == []


@pytest.mark.parametrize("kind", ["code", "principal", "epic"])
def test_target_design_with_another_kind_is_a_usage_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    kind: str,
) -> None:
    """[Tier C - Integration] --target design with a kind other than critic exits 2 before any call."""
    repo = design_repo(tmp_path)
    stub = make_stub()

    code = run_command(
        repo,
        monkeypatch,
        "run",
        "--kind",
        kind,
        "--target",
        "design",
        "--epic-dir",
        ds.EPIC,
        "--base",
        "main",
    )

    assert code == 2
    assert "--target" in capsys.readouterr().err
    assert stub.calls == []

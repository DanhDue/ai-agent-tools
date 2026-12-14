"""Tier C tests of `run_external_review.py run --kind critic --target design` and `critic-decision`.

Covers BDD scenarios:
- DTRP-ST-04: A design oppose under Full Auto Mode disarms and stops
- DTRP-ST-06: An overruled oppose does not halt a re-armed run
- DTRP-AR-03: The design pass leaves the first review provider alone
- DTRP-AR-04: A design pass run by hand halts nothing
- DTRP-AR-08: The exclusion follows the agy pool, not the host profile
- DTRP-AR-09: A disabled pool profile does not make agy the first review provider

`run_external_review.main` runs in process in a repository built inside `tmp_path`, with both home
directories inside `tmp_path` and the four override hooks of `StubProvider` installed, so no
provider binary, quota service or agy pool is reached. The two pool scenarios serve the real pool
module from a pool file inside `tmp_path`.
"""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import pytest
import vint_support

import dtrp_support as ds

RECORD_PATH = f"{ds.EPIC_PATH}/critic_design.json"
OBJECTION = "two services own the same table"
OVERRULE = "Proceed: the table split is planned in the next epic"
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]
BUCKETS = ("gemini5h", "geminiWeekly", "argonWeekly", "claude5h")
SUFFICIENT = {"status": "ACTIVE", **{name: {"fraction": 0.9} for name in BUCKETS}}
DEPLETED = {"status": "ACTIVE", **{name: {"fraction": 0.01} for name in BUCKETS}}
OPPOSE_LINE = re.compile(
    r"^DESIGN_CRITIC_OPPOSE: provider=codex family=openai design=[0-9a-f]{12}$",
    re.MULTILINE,
)
StubFactory = Callable[..., ds.StubProvider]


def rer() -> ModuleType:
    """`run_external_review.py`, imported in the test body so a missing symbol fails the test."""
    return vint_support.load_script_module("run_external_review")


def critic() -> ModuleType:
    return vint_support.load_script_module("critic_review")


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
    """The pool file of the fixture home, served by the real pool module; yields the leases file.

    The quota fetcher answers one payload per agy profile and an empty one for every other provider.
    """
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


def read_record(repo: Path) -> dict[str, Any]:
    record = json.loads((repo / RECORD_PATH).read_text(encoding="utf-8"))
    assert isinstance(record, dict)
    return record


def commit_record(repo: Path) -> None:
    """Commit the design record alone; the Full Auto state files stay untracked."""
    vint_support.git(repo, "add", RECORD_PATH)
    vint_support.git(repo, "commit", "-q", "-m", "[DEMO] Record design critic review")


def stdout_lines(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return capsys.readouterr().out.splitlines()


def test_dtrp_st_04_a_design_oppose_under_full_auto_mode_disarms_and_stops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] A design oppose under Full Auto Mode disarms and stops."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 4, captured.err
    assert stub.calls == [("codex", "default")]
    assert OPPOSE_LINE.search(captured.out), captured.out
    record = read_record(repo)
    assert record["position"] == "oppose"
    assert record["design_sha"] == critic().design_fingerprint(repo, ds.EPIC)
    state = ds.full_auto_state(repo)
    assert state["armed"] is False
    assert state["disarmed_reason"] == "DESIGN_CRITIC_OPPOSE"
    pending = ds.pending_decision(repo)
    assert pending is not None
    assert pending["kind"] == "blocker"
    assert OBJECTION in pending["reason"]


def test_dtrp_st_06_an_overruled_oppose_does_not_halt_a_re_armed_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-06] [Tier C - Integration] An overruled oppose does not halt a re-armed run."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)
    assert run_design(repo, monkeypatch, "--auto-quota") == 4
    commit_record(repo)
    capsys.readouterr()

    code = run_command(
        repo,
        monkeypatch,
        "critic-decision",
        "--epic-dir",
        ds.EPIC,
        "--decision",
        OVERRULE,
    )

    assert code == 0, capsys.readouterr().err
    record = read_record(repo)
    assert record["overrule"]["words"] == OVERRULE
    assert record["overrule"]["design_sha"] == record["design_sha"]
    assert record["overrule"]["recorded_at"]
    commit_record(repo)
    ds.arm_full_auto(repo)
    stub.calls.clear()

    code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == []
    assert ds.full_auto_state(repo)["armed"] is True
    assert ds.full_auto_module().is_full_auto_armed(repo, ds.EPIC) is True
    code = run_command(
        repo, monkeypatch, "critic-report", "--epic-dir", ds.EPIC, "--base", "main"
    )
    assert code == 0
    report = [line for line in stdout_lines(capsys) if "overruled by Role 1.0" in line]
    assert len(report) == 1
    assert OVERRULE in report[0]


def test_an_overrule_given_for_another_design_does_not_continue_an_armed_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] An overrule that was given for another design does not continue an armed pass."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)
    assert run_design(repo, monkeypatch, "--auto-quota") == 4
    commit_record(repo)
    capsys.readouterr()
    decision = ["critic-decision", "--epic-dir", ds.EPIC, "--decision", OVERRULE]

    code = run_command(repo, monkeypatch, *decision)

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert "notice:" not in captured.err
    record = read_record(repo)
    record["overrule"]["design_sha"] = "0" * 64
    (repo / RECORD_PATH).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    commit_record(repo)
    ds.arm_full_auto(repo)
    stub.calls.clear()

    code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 4, captured.err
    assert OPPOSE_LINE.search(captured.out), captured.out
    assert stub.calls == []
    assert ds.full_auto_state(repo)["armed"] is False


def test_critic_decision_on_a_record_of_an_earlier_design_prints_a_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] critic-decision names the design its overrule covers when the record is not for the current design."""
    repo = design_repo(tmp_path)
    make_stub(position="oppose", objection=OBJECTION)
    assert run_design(repo, monkeypatch, "--auto-quota") == 0
    commit_record(repo)
    bdd = repo / ds.EPIC_PATH / "bdd_scenarios.md"
    vint_support.commit(
        repo,
        "[DEMO] Change the design",
        {f"{ds.EPIC_PATH}/bdd_scenarios.md": bdd.read_text(encoding="utf-8") + "\n"},
    )
    capsys.readouterr()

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
    assert code == 0, captured.err
    assert "notice: the design record is for design" in captured.err
    assert "not the current design" in captured.err
    assert read_record(repo)["overrule"]["words"] == OVERRULE


def test_dtrp_st_06_a_new_provider_call_replaces_the_record_and_with_it_the_overrule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-06] [Tier C - Integration] A new provider call replaces the record and with it the overrule."""
    repo = design_repo(tmp_path)
    stub = make_stub(position="oppose", objection=OBJECTION)
    assert run_design(repo, monkeypatch, "--auto-quota") == 0
    commit_record(repo)
    args = ["critic-decision", "--epic-dir", ds.EPIC, "--decision", OVERRULE]
    assert run_command(repo, monkeypatch, *args) == 0
    commit_record(repo)
    stub.calls.clear()

    code = run_design(repo, monkeypatch, "--auto-quota", "--force")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    assert "overrule" not in read_record(repo)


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
    """[DTRP-ST-06] [Tier C - Integration] critic-decision exits 2 and writes nothing for a missing record, another position or blank words."""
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

    assert code == 2
    assert capsys.readouterr().err.startswith("error:")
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
    """[DTRP-AR-03] [Tier C - Integration] The design pass leaves the first review provider alone."""
    repo = design_repo(tmp_path)
    stub = make_stub()

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    assert read_record(repo)["provider"] == "codex"
    commit_record(repo)
    write_settings(tmp_path, priority=["codex", "claude", "kiro"])
    stub.calls.clear()
    capsys.readouterr()

    code = run_design(repo, monkeypatch, "--auto-quota", "--force")

    assert code == 3
    assert stub.calls == []
    assert any(
        line.startswith("CRITIC_REVIEW: missing") for line in stdout_lines(capsys)
    )


def test_dtrp_ar_03_an_explicit_critic_priority_is_followed_without_an_exclusion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-03] [Tier C - Integration] An explicit review.critic_priority is followed as written, with no exclusion."""
    write_settings(
        tmp_path, priority=["codex", "claude", "kiro"], critic_priority=["codex"]
    )
    repo = design_repo(tmp_path)
    stub = make_stub()
    eligibility = ["critic-eligibility", "--epic-dir", ds.EPIC, "--target", "design"]

    assert run_command(repo, monkeypatch, *eligibility) == 0

    assert stub.quota_reads == []
    assert (
        "CRITIC_ELIGIBLE: codex design_family=anthropic order=explicit"
        in stdout_lines(capsys)
    )
    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.quota_reads == ["codex"]
    assert stub.calls == [("codex", "default")]
    assert read_record(repo)["provider"] == "codex"


def test_dtrp_ar_04_a_design_pass_run_by_hand_halts_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-04] [Tier C - Integration] A design pass run by hand halts nothing."""
    repo = design_repo(tmp_path)
    stub = make_stub(position="oppose", objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    assert read_record(repo)["position"] == "oppose"
    assert not (repo / ds.STATE_PATH / f"full_auto_decisions.{ds.EPIC}.jsonl").exists()
    assert ds.decision_ledger(repo) == []
    assert ds.pending_decision(repo) is None


@pytest.mark.parametrize(
    ("priority", "position", "exit_code", "trigger"),
    [
        pytest.param(REVIEW_PRIORITY, "no-objection", 0, None, id="no-objection"),
        pytest.param(
            REVIEW_PRIORITY, "concerns", 0, "DESIGN_CRITIC_CONCERNS", id="concerns"
        ),
        pytest.param(
            ["claude", "kiro"], "oppose", 3, "DESIGN_CRITIC_MISSING", id="no-provider"
        ),
    ],
)
def test_dtrp_st_04_an_armed_pass_without_an_oppose_keeps_its_exit_code_and_stays_armed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    priority: Sequence[str],
    position: str,
    exit_code: int,
    trigger: str | None,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] An armed design pass that is not an oppose keeps its exit code, logs by rule and stays armed."""
    write_settings(tmp_path, priority=priority)
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    make_stub(position=position, objection=OBJECTION)

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == exit_code, capsys.readouterr().err
    assert [entry["trigger"] for entry in ds.decision_ledger(repo)] == (
        [trigger] if trigger else []
    )
    assert ds.full_auto_state(repo)["armed"] is True
    assert ds.pending_decision(repo) is None


def test_dtrp_st_04_a_record_of_an_earlier_design_is_not_the_outcome_of_this_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] A stale oppose record is not the outcome of a pass that produced none."""
    write_settings(tmp_path, priority=["claude", "kiro"])
    repo = design_repo(tmp_path)
    ds.commit_critic_record(repo, target="design", position="oppose")
    bdd = repo / ds.EPIC_PATH / "bdd_scenarios.md"
    vint_support.commit(
        repo,
        "[DEMO] Change the design",
        {f"{ds.EPIC_PATH}/bdd_scenarios.md": bdd.read_text(encoding="utf-8") + "\n"},
    )
    ds.arm_full_auto(repo)
    stub = make_stub()

    code = run_design(repo, monkeypatch, "--auto-quota")

    assert code == 3, capsys.readouterr().err
    assert stub.calls == []
    assert [entry["trigger"] for entry in ds.decision_ledger(repo)] == [
        "DESIGN_CRITIC_MISSING"
    ]
    assert ds.full_auto_state(repo)["armed"] is True


def test_dtrp_st_04_a_critic_that_modifies_the_tree_applies_no_outcome_under_full_auto_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-04] [Tier C - Integration] A pass stopped by a modified tree applies nothing: no ledger entry, no halt, no pending decision, still armed."""
    repo = design_repo(tmp_path)
    ds.arm_full_auto(repo)
    stub = make_stub(position="oppose", objection=OBJECTION)

    def append_line(cwd: Path) -> None:
        with (cwd / "README.md").open("a", encoding="utf-8") as handle:
            handle.write("# added by the critic\n")

    stub.callbacks["codex"] = append_line

    code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 2
    assert "reviewer modified working tree" in captured.err
    assert "DESIGN_CRITIC_OPPOSE" not in captured.out
    assert stub.calls == [("codex", "default")]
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
    """[DTRP-AR-08] [Tier C - Integration] The exclusion follows the agy pool, not the host profile."""
    monkeypatch.setenv("AGY_PROFILE", "hostP")
    repo = design_repo(tmp_path)
    stub = make_stub()
    pool = [{"profile": "poolA", "priority": 1, "max_concurrent": 1}]
    quotas = {"hostP": DEPLETED, "poolA": SUFFICIENT}

    with agy_pool(tmp_path, pool, quotas) as leases:
        code = run_design(repo, monkeypatch, "--auto-quota")

        assert code == 0, capsys.readouterr().err
        assert stub.calls == [("codex", "default")]
        assert not leases.exists()
        eligibility = [
            "critic-eligibility",
            "--epic-dir",
            ds.EPIC,
            "--target",
            "design",
        ]
        assert run_command(repo, monkeypatch, *eligibility) == 0
        assert not leases.exists()

    assert (
        "CRITIC_ELIGIBLE: codex design_family=anthropic order=derived"
        in stdout_lines(capsys)
    )


def test_dtrp_ar_09_a_disabled_pool_profile_does_not_make_agy_the_first_review_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-09] [Tier C - Integration] A disabled pool profile does not make agy the first review provider."""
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

        code = run_command(repo, monkeypatch, *eligibility)

        listed = capsys.readouterr()
        assert code == 0, listed.err
        assert (
            "CRITIC_ELIGIBLE: agy design_family=anthropic order=derived"
            in listed.out.splitlines()
        )
        assert leases.read_bytes() == before
        code = run_design(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 3, captured.err
    assert stub.calls == []
    assert any(
        line.startswith("CRITIC_REVIEW: missing") for line in captured.out.splitlines()
    )
    assert not (repo / RECORD_PATH).exists()


def test_a_quota_read_that_raises_does_not_make_that_provider_the_first_review_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] A provider whose quota read raises is not accepted, so it is not the first review provider the design pass leaves alone."""
    write_settings(tmp_path, priority=["codex", "claude", "kiro"])
    repo = design_repo(tmp_path)
    stub = make_stub()

    def fetch(cli: str, profile: str | None = None) -> dict[str, Any]:
        if cli == "codex":
            raise RuntimeError("quota service down")
        return stub._fetch(cli, profile)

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

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert (
        "CRITIC_ELIGIBLE: codex design_family=anthropic order=derived"
        in captured.out.splitlines()
    )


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

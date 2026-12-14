"""Tier C tests of `run_external_review.py run --kind critic`, `critic-eligibility` and `critic-report`.

Covers BDD scenarios:
- DTRP-HP-07: A critic code pass records a position bound to the code tree
- DTRP-HP-12: critic-eligibility lists the eligible providers without calling any
- DTRP-EC-14: An HLD without a Design model line falls back to the architect binding
- DTRP-ST-03: A current record is reused and --force calls a provider again
- DTRP-AR-02: An explicit list is followed in order and never overrides the family rule
- DTRP-AR-05: Existing review kinds keep their stopping behaviour
- DTRP-FR-01: No eligible provider yields exit 3 and no record
- DTRP-FR-02: An unparsable reply moves on to the next candidate
- DTRP-FR-03: A critic that modifies the working tree is rejected
- DTRP-FR-04: A dirty tree is refused before any call
- DTRP-FR-07: An exhausted explicit list never reaches a provider outside it

`run_external_review.main` runs in process in a repository built inside `tmp_path`, with both home
directories inside `tmp_path` and the four override hooks of `StubProvider` installed, so no
provider binary, quota service or agy pool is reached.
"""

from __future__ import annotations

import contextlib
import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
import vint_support

import dtrp_support as ds

RECORD_PATH = f"{ds.EPIC_PATH}/critic_review.json"
OBJECTION = "src/calc.py:4 retries forever"
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]
COMMIT_REFUSAL = "commit or stash your changes before a review"
NO_PROVIDER_LINE = "CRITIC_REVIEW: missing — no eligible provider"
EXHAUSTED_LINE = "CRITIC_REVIEW: missing — all candidates exhausted"
VERDICT_LINE = re.compile(
    r"^CRITIC_REVIEW: position=concerns provider=codex family=openai "
    r"code_tree=[0-9a-f]{12}$",
    re.MULTILINE,
)
StubFactory = Callable[..., ds.StubProvider]


def rer() -> ModuleType:
    """`run_external_review.py`, imported in the test body so a missing symbol fails the test."""
    return vint_support.load_script_module("run_external_review")


def write_settings(
    tmp_path: Path,
    *,
    priority: list[str] | None = None,
    critic_priority: list[str] | None = None,
    architect: str | None = None,
    providers: dict[str, Any] | None = None,
) -> None:
    """The review settings of the BDD suite, as the global persona layer inside `tmp_path`."""
    review: dict[str, Any] = {"provider_priority": priority or REVIEW_PRIORITY}
    if critic_priority is not None:
        review["critic_priority"] = critic_priority
    if providers is not None:
        review["providers"] = providers
    layer: dict[str, Any] = {"schema_version": 1, "review": review}
    if architect is not None:
        layer["overrides"] = {
            "ai_architect_reviewer": {"model": architect, "effort": "high"}
        }
    path = tmp_path / "home" / ".d3nexus" / "personas.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(layer), encoding="utf-8")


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


def with_change(tmp_path: Path, **options: Any) -> Path:
    """The fixture repository with one production change committed."""
    repo = ds.make_design_repo(tmp_path, **options)
    ds.production_change(repo)
    return repo


def prepare_code_review(repo: Path) -> None:
    """Give the fixture epic what the pre-checks of a code review read: a test per scenario and its results."""
    names = [sid.lower().replace("-", "_") for sid, _ in ds.SCENARIO_TIERS]
    tests = "".join(
        f"# [{sid}]\ndef test_{name}() -> None:\n    pass\n\n"
        for (sid, _), name in zip(ds.SCENARIO_TIERS, names)
    )
    vint_support.commit(
        repo, "[DEMO] Add scenario tests", {"tests/test_demo.py": tests}
    )
    cases = "".join(
        f'<testcase name="test_{name}" classname="tests.integration.test_demo"/>'
        for name in names
    )
    results = repo / "build" / "test-results" / "int.xml"
    results.parent.mkdir(parents=True)
    results.write_text(
        f'<testsuites><testsuite name="demo">{cases}</testsuite></testsuites>\n',
        encoding="utf-8",
    )


def run_critic(
    repo: Path, monkeypatch: pytest.MonkeyPatch, *args: str, base: str = "main"
) -> int:
    """`run_external_review.py run --kind critic` for the fixture epic, in `repo`."""
    monkeypatch.chdir(repo)
    return rer().main(
        ["run", "--kind", "critic", "--epic-dir", ds.EPIC, "--base", base, *args]
    )


def read_record(repo: Path) -> dict[str, Any]:
    record = json.loads((repo / RECORD_PATH).read_text(encoding="utf-8"))
    assert isinstance(record, dict)
    return record


def commit_record(repo: Path) -> None:
    vint_support.git(repo, "add", "-A")
    vint_support.git(repo, "commit", "-q", "-m", "[DEMO] Record critic review")


def test_dtrp_hp_07_a_critic_code_pass_records_a_position_bound_to_the_code_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-HP-07] [Tier C - Integration] A critic code pass records a position bound to the code tree."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("codex", "default")]
    expected = {
        "position": "concerns",
        "strongest_objection": OBJECTION,
        "provider": "codex",
        "profile": "default",
        "family": "openai",
        "design_model": ["claude-opus-5-5"],
        "design_model_source": "hld",
        "code_tree_sha": vint_support.load_script_module(
            "critic_review"
        ).critic_tree_fingerprint(repo),
    }
    record = read_record(repo)
    assert {name: record[name] for name in expected} == expected
    assert VERDICT_LINE.search(captured.out), captured.out
    assert vint_support.git(repo, "status", "--porcelain") == f"?? {RECORD_PATH}"


def test_dtrp_hp_12_critic_eligibility_lists_the_eligible_providers_without_calling_any(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-HP-12] [Tier C - Integration] critic-eligibility lists the eligible providers without calling any."""
    repo = ds.make_design_repo(tmp_path)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main(["critic-eligibility", "--epic-dir", ds.EPIC])

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == []
    assert stub.quota_reads == []
    assert (
        "CRITIC_ELIGIBLE: codex,agy design_family=anthropic order=derived"
        in captured.out.splitlines()
    )
    assert "claude skipped" in captured.err


@pytest.mark.parametrize(
    ("settings", "line"),
    [
        pytest.param(
            {"critic_priority": ["agy:poolA", "codex"]},
            "CRITIC_ELIGIBLE: agy:poolA,codex design_family=anthropic order=explicit",
            id="explicit",
        ),
        pytest.param(
            {"priority": ["claude", "kiro"]},
            "CRITIC_ELIGIBLE: none design_family=anthropic order=derived",
            id="none",
        ),
    ],
)
def test_dtrp_hp_12_critic_eligibility_prints_the_explicit_order_and_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    settings: dict[str, Any],
    line: str,
) -> None:
    """[DTRP-HP-12] [Tier C - Integration] critic-eligibility prints the explicit order and the none line."""
    repo = ds.make_design_repo(tmp_path)
    write_settings(tmp_path, **settings)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main(["critic-eligibility", "--epic-dir", ds.EPIC])

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == []
    assert line in captured.out.splitlines()


def test_dtrp_ec_14_an_hld_without_a_design_model_line_falls_back_to_the_architect_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-EC-14] [Tier C - Integration] An HLD without a Design model line falls back to the architect binding."""
    write_settings(tmp_path, architect="claude-opus")
    repo = with_change(
        tmp_path,
        hld=ds.feature_hld(design_model=None, status="Packaged"),
        packaged=True,
    )
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    record = read_record(repo)
    assert record["design_model_source"] == "binding"
    assert record["design_family"] == ["anthropic"]


def test_dtrp_st_03_a_current_record_is_reused_and_force_calls_a_provider_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-03] [Tier C - Integration] A current record is reused and --force calls a provider again."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)
    assert run_critic(repo, monkeypatch, "--auto-quota") == 0
    commit_record(repo)
    stub.calls.clear()
    capsys.readouterr()

    assert run_critic(repo, monkeypatch, "--auto-quota") == 0

    captured = capsys.readouterr()
    assert stub.calls == []
    assert VERDICT_LINE.search(captured.out), captured.out
    assert run_critic(repo, monkeypatch, "--auto-quota", "--force") == 0
    assert stub.calls == [("codex", "default")]


def test_dtrp_ar_02_an_explicit_list_is_followed_in_order_and_never_overrides_the_family_rule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-02] [Tier C - Integration] An explicit list is followed in order and never overrides the family rule."""
    write_settings(tmp_path, critic_priority=["claude", "agy:poolA", "codex"])
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA"])

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("agy", "poolA")]
    assert re.search(r"claude skipped:.*design family 'anthropic'", captured.err)
    record = read_record(repo)
    assert (record["provider"], record["profile"], record["family"]) == (
        "agy",
        "poolA",
        "google",
    )


def test_an_agy_entry_outside_the_pool_is_skipped_with_a_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] An agy entry whose profile is not in the pool is skipped with a notice."""
    write_settings(tmp_path, critic_priority=["agy:poolB", "codex"])
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA"])

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("codex", "default")]
    assert re.search(r"agy:poolB skipped:.*not in the agy pool", captured.err)


@pytest.mark.parametrize(
    ("cli", "calls", "exit_code"),
    [
        pytest.param("agy", [("agy", "default")], 0, id="eligible-provider"),
        pytest.param("claude", [], 3, id="design-family-provider"),
    ],
)
def test_cli_restricts_the_candidates_to_one_entry_and_keeps_the_family_rule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    cli: str,
    calls: list[tuple[str, str]],
    exit_code: int,
) -> None:
    """[Tier C - Integration] --cli restricts the candidates to one entry and the family rule still applies."""
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--cli", cli)

    assert code == exit_code, capsys.readouterr().err
    assert stub.calls == calls


def test_dtrp_ar_05_existing_review_kinds_keep_their_stopping_behaviour(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-05] [Tier C - Integration] Existing review kinds keep their stopping behaviour."""
    repo = with_change(tmp_path)
    prepare_code_review(repo)
    stub = make_stub()
    stub.outputs["codex"] = "I reviewed the change and found nothing to report.\n"
    monkeypatch.chdir(repo)

    code = rer().main(
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            ds.EPIC,
            "--base",
            "main",
            "--cli",
            "codex",
            "--no-receipt-check",
        ]
    )

    assert code == 2, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    assert not (repo / RECORD_PATH).exists()


def test_a_critic_pass_leaves_the_epic_heartbeat_alone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] A critic pass writes no review round to the epic heartbeat."""
    writes: list[str] = []
    state_envelope = SimpleNamespace(
        read_json_safe=lambda path, default: default,
        resolve_shared_devtool_dirs=lambda root: [],
        update_epic_heartbeat=lambda *args, **options: writes.append("heartbeat"),
        clear_pending_decision=lambda *args, **options: writes.append("decision"),
    )
    monkeypatch.setitem(sys.modules, "_state_envelope", state_envelope)
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default")]
    assert writes == []


def test_dtrp_fr_01_no_eligible_provider_yields_exit_3_and_no_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-01] [Tier C - Integration] No eligible provider yields exit 3 and no record."""
    write_settings(tmp_path, priority=["claude", "kiro"])
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 3
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()
    assert any(
        line.startswith(NO_PROVIDER_LINE) for line in captured.out.splitlines()
    ), captured.out


def test_dtrp_fr_02_an_unparsable_reply_moves_on_to_the_next_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-02] [Tier C - Integration] An unparsable reply moves on to the next candidate."""
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.outputs["codex"] = "I looked at the change and have no objection.\n"

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert code == 0, capsys.readouterr().err
    assert stub.calls == [("codex", "default"), ("agy", "default")]
    assert read_record(repo)["provider"] == "agy"


def test_dtrp_fr_03_a_critic_that_modifies_the_working_tree_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-03] [Tier C - Integration] A critic that modifies the working tree is rejected."""
    repo = with_change(tmp_path)
    stub = make_stub()

    def append_line(cwd: Path) -> None:
        with (cwd / "src/calc.py").open("a", encoding="utf-8") as handle:
            handle.write("# added by the critic\n")

    stub.callbacks["codex"] = append_line

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 2
    assert "reviewer modified working tree" in captured.err
    assert stub.calls == [("codex", "default")]
    assert not (repo / RECORD_PATH).exists()


def test_dtrp_fr_04_a_dirty_tree_is_refused_before_any_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-04] [Tier C - Integration] A dirty tree is refused before any call."""
    repo = with_change(tmp_path)
    with (repo / "src/calc.py").open("a", encoding="utf-8") as handle:
        handle.write("# uncommitted edit\n")
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert code == 2
    assert COMMIT_REFUSAL in capsys.readouterr().err
    assert stub.calls == []


def test_dtrp_fr_07_an_exhausted_explicit_list_never_reaches_a_provider_outside_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-07] [Tier C - Integration] An exhausted explicit list never reaches a provider outside it."""
    write_settings(tmp_path, critic_priority=["codex"])
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.low.add("codex")

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 3
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()
    assert re.search(r"codex.*quota", captured.err)
    assert "agy" not in captured.err
    assert EXHAUSTED_LINE in captured.out.splitlines()


def test_a_change_without_production_paths_needs_no_critic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] An epic with no production change prints not required and calls nothing."""
    repo = ds.make_design_repo(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == []
    assert "CRITIC_REVIEW: not required" in captured.out.splitlines()
    assert not (repo / RECORD_PATH).exists()


@pytest.mark.parametrize(
    ("args", "base"),
    [
        pytest.param(("--auto-quota",), "no-such-ref", id="unknown-base-ref"),
        pytest.param(("--auto-quota", "--model", "opus"), "main", id="model-argument"),
        pytest.param(
            ("--cli", "codex", "--profile", "poolA"), "main", id="profile-argument"
        ),
    ],
)
def test_a_usage_error_exits_2_before_any_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    args: tuple[str, ...],
    base: str,
) -> None:
    """[Tier C - Integration] A bad base ref or argument exits 2 with an error and no call."""
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, *args, base=base)

    assert code == 2
    assert capsys.readouterr().err.startswith("error:")
    assert stub.calls == []
    assert not (repo / RECORD_PATH).exists()


def test_critic_report_prints_the_gate_5_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] critic-report prints the lines of the Gate 5 block for the base ref."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)
    assert run_critic(repo, monkeypatch, "--auto-quota") == 0
    commit_record(repo)
    stub.calls.clear()
    capsys.readouterr()

    code = rer().main(["critic-report", "--epic-dir", ds.EPIC, "--base", "main"])

    captured = capsys.readouterr()
    block = vint_support.load_script_module("critic_review").render_gate5_block(
        repo, ds.EPIC, "main"
    )
    assert code == 0, captured.err
    assert captured.out.splitlines() == block
    assert f"  - Strongest objection: {OBJECTION}" in block
    assert stub.calls == []


@pytest.mark.parametrize(
    "command",
    [["critic-eligibility"], ["critic-report", "--base", "main"]],
    ids=["critic-eligibility", "critic-report"],
)
def test_critic_eligibility_and_critic_report_refuse_a_missing_epic_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    command: list[str],
) -> None:
    """[Tier C - Integration] critic-eligibility and critic-report exit 2 for an epic directory that does not exist."""
    repo = with_change(tmp_path)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main([*command, "--epic-dir", "no_such_epic"])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.err.startswith("error: epic directory not found")
    assert captured.out == ""
    assert stub.calls == []


def test_a_candidate_skipped_before_a_record_is_not_reported_as_exhausted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] A critic candidate that produced no record is skipped with a notice, not reported as an exhausted review."""
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.low.add("codex")

    code = run_critic(repo, monkeypatch, "--auto-quota")

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("agy", "default")]
    assert read_record(repo)["provider"] == "agy"
    assert "all review provider/profile candidates exhausted" not in captured.err
    assert "codex/default: SKIPPED" in captured.err


def test_critic_report_refuses_a_base_without_a_merge_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] The Gate 5 block fails closed when the base ref shares no history with HEAD."""
    repo = with_change(tmp_path)
    make_stub()
    sha = vint_support.git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit-tree",
        "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
        "-m",
        "unrelated",
    )
    vint_support.git(repo, "branch", "other", sha.strip())

    with pytest.raises(RuntimeError):
        vint_support.load_script_module("critic_review").render_gate5_block(
            repo, ds.EPIC, "other"
        )
    monkeypatch.chdir(repo)
    capsys.readouterr()

    code = rer().main(["critic-report", "--epic-dir", ds.EPIC, "--base", "other"])

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_collect_facts_runs_the_audit_with_critic_not_due(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[Tier A - Unit] The facts of a review round come from an audit that reports nothing about the critic."""
    module = rer()
    recorded: list[tuple[str, list[str]]] = []

    def fake(
        label: str,
        command: list[str] | str,
        root: Path,
        timeout: int,
        shell: bool = False,
    ) -> tuple[int, str, str]:
        recorded.append((label, list(command)))
        return 0, "", ""

    monkeypatch.setattr(module, "run_gate", fake)

    module.collect_facts(tmp_path, ds.EPIC, "main", "# Demo\n", 10)

    label, command = recorded[0]
    assert label == "audit_epic.py"
    assert command[-5:] == ["--epic-dir", ds.EPIC, "--base", "main", "--critic-not-due"]


@pytest.mark.parametrize(
    ("critic_priority", "profile", "calls", "exit_code"),
    [
        pytest.param(["agy:poolA", "codex"], "poolB", [], 3, id="unlisted-profile"),
        pytest.param(
            ["agy:poolA", "codex"], "poolA", [("agy", "poolA")], 0, id="listed-profile"
        ),
        pytest.param(
            ["codex", "agy"], "poolB", [("agy", "poolB")], 0, id="unpinned-agy-entry"
        ),
        pytest.param(None, "poolB", [("agy", "poolB")], 0, id="derived-order"),
    ],
)
def test_cli_agy_with_a_profile_never_spends_an_account_the_critic_priority_leaves_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    critic_priority: list[str] | None,
    profile: str,
    calls: list[tuple[str, str]],
    exit_code: int,
) -> None:
    """[Tier C - Integration] --profile pins an unpinned agy entry and never replaces the profile an entry names."""
    write_settings(tmp_path, critic_priority=critic_priority)
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA", "poolB"])

    code = run_critic(repo, monkeypatch, "--cli", "agy", "--profile", profile)

    captured = capsys.readouterr()
    assert code == exit_code, captured.err
    assert stub.calls == calls
    if exit_code == 3:
        assert NO_PROVIDER_LINE in captured.out.splitlines()
        assert f"agy:{profile} skipped" in captured.err
        assert not (repo / RECORD_PATH).exists()


@pytest.mark.parametrize(
    ("thinking", "codex_effort", "claude_effort"),
    [
        pytest.param((), "model_reasoning_effort=extra-high", "low", id="configured"),
        pytest.param(
            ("--thinking-level", "medium"),
            "model_reasoning_effort=medium",
            "medium",
            id="explicit-thinking-level",
        ),
    ],
)
def test_a_critic_candidate_tried_after_a_failed_one_keeps_its_own_effort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    thinking: tuple[str, ...],
    codex_effort: str,
    claude_effort: str,
) -> None:
    """[Tier C - Integration] The next critic candidate runs at its own configured effort, not at the one the failed candidate resolved."""
    write_settings(
        tmp_path,
        critic_priority=["codex", "claude"],
        providers={
            "codex": {"model": "gpt-6.1-sol", "effort": "xhigh"},
            "claude": {"model": "opus", "effort": "low"},
        },
    )
    repo = with_change(tmp_path, hld=ds.feature_hld(design_model="gemini-4-neon-xhigh"))
    stub = make_stub(position="concerns", objection=OBJECTION)
    stub.outputs["codex"] = "no reply block"

    code = run_critic(repo, monkeypatch, *thinking)

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("codex", "default"), ("claude", "default")]
    assert codex_effort in stub.commands[0]
    claude = stub.commands[1]
    assert claude[claude.index("--effort") + 1] == claude_effort
    assert read_record(repo)["provider"] == "claude"

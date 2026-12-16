"""Tier C tests of retired `run_external_review.py run --kind critic` / `critic-eligibility` and active `review-report` (`critic-report`).

Under ADR 0002 (`merged_red_team_review_consolidation`), active standalone `run --kind critic`
and `critic-eligibility` CLI execution is retired (exits 2 with migration guidance and calls
zero providers), while `review-report` (and its `critic-report` alias) continues rendering the
Gate 5 Red-Team Review & Least-Confident Decisions block.

Covers BDD scenarios (updated for ADR 0002 retirement):
- DTRP-HP-07: Retired `run --kind critic` exits 2 without calling providers or writing `critic_review.json`
- DTRP-HP-12: Retired `critic-eligibility` exits 2 without calling providers
- DTRP-EC-14: Retired `run --kind critic` exits 2 regardless of HLD Design model line
- DTRP-ST-03: Retired `run --kind critic` exits 2 even with `--force`
- DTRP-AR-02: Retired `run --kind critic` exits 2 regardless of legacy `critic_priority`
- DTRP-AR-05: Existing review kinds keep their stopping behaviour
- DTRP-FR-01: Retired `run --kind critic` exits 2 with zero provider calls
- DTRP-FR-02: Retired `run --kind critic` exits 2 before reading provider output
- DTRP-FR-03: Retired `run --kind critic` exits 2 without invoking providers
- DTRP-FR-04: Retired `run --kind critic` exits 2 on dirty trees without calling providers
- DTRP-FR-07: Retired `run --kind critic` exits 2 without touching provider quota or binaries
"""

from __future__ import annotations

import contextlib
import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import dtrp_support as ds
import pytest
import vint_support

RECORD_PATH = f"{ds.EPIC_PATH}/critic_review.json"
OBJECTION = "src/calc.py:4 retries forever"
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]
RETIRED_MARKER = "retired under ADR 0002"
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


def seed_legacy_code_record(repo: Path, *, objection: str = OBJECTION) -> None:
    """Commit a valid historical `critic_review.json` so `review-report`/`critic-report` fallback can be tested."""
    critic_mod = vint_support.load_script_module("critic_review")
    head_sha = vint_support.git(repo, "rev-parse", "HEAD").strip()
    record = critic_mod.build_record(
        {
            "candidate_sha": head_sha,
            "position": "concerns",
            "strongest_objection": objection,
            "assumptions_introduced": [
                {
                    "assumption": "bounded retry",
                    "breaks_if_wrong": "infinite loop",
                }
            ],
            "maintainability_cost": "low",
            "simpler_alternative": "none",
            "would_a_stranger_understand": "yes",
            "stranger_missing": "",
        },
        target="code",
        bound_sha=critic_mod.critic_tree_fingerprint(repo),
        head_sha=head_sha,
        candidate=SimpleNamespace(
            provider="codex", model_id="gpt-6.1-sol", family="openai"
        ),
        profile="default",
        design_models=["claude-opus-5-5"],
        design_family=["anthropic"],
        design_model_source="hld",
    )
    (repo / RECORD_PATH).write_text(
        json.dumps(record, indent=2) + "\n", encoding="utf-8"
    )
    vint_support.git(repo, "add", RECORD_PATH)
    vint_support.git(repo, "commit", "-q", "-m", "[DEMO] Seed legacy critic review")


def assert_retired(
    code: int,
    captured: pytest.CaptureResult[str],
    stub: ds.StubProvider,
    repo: Path,
) -> None:
    assert code == 2
    assert RETIRED_MARKER in captured.err
    assert stub.calls == []
    assert stub.quota_reads == []
    assert not (repo / RECORD_PATH).exists()


def test_dtrp_hp_07_a_critic_code_pass_records_a_position_bound_to_the_code_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-HP-07] [Tier C - Integration] Retired `run --kind critic` exits 2 under ADR 0002 without calling providers."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_hp_12_critic_eligibility_lists_the_eligible_providers_without_calling_any(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-HP-12] [Tier C - Integration] Retired `critic-eligibility` exits 2 under ADR 0002 without calling providers."""
    repo = ds.make_design_repo(tmp_path)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main(["critic-eligibility", "--epic-dir", ds.EPIC])

    assert_retired(code, capsys.readouterr(), stub, repo)


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({"critic_priority": ["agy:poolA", "codex"]}, id="explicit"),
        pytest.param({"priority": ["claude", "kiro"]}, id="none"),
    ],
)
def test_dtrp_hp_12_critic_eligibility_prints_the_explicit_order_and_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    settings: dict[str, Any],
) -> None:
    """[DTRP-HP-12] [Tier C - Integration] Retired `critic-eligibility` exits 2 regardless of configured priority lists."""
    repo = ds.make_design_repo(tmp_path)
    write_settings(tmp_path, **settings)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main(["critic-eligibility", "--epic-dir", ds.EPIC])

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_ec_14_an_hld_without_a_design_model_line_falls_back_to_the_architect_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-EC-14] [Tier C - Integration] Retired `run --kind critic` exits 2 even when HLD omits Design model."""
    write_settings(tmp_path, architect="claude-opus")
    repo = with_change(
        tmp_path,
        hld=ds.feature_hld(design_model=None, status="Packaged"),
        packaged=True,
    )
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_st_03_a_current_record_is_reused_and_force_calls_a_provider_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-ST-03] [Tier C - Integration] Retired `run --kind critic` exits 2 with and without `--force`."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)

    assert_retired(
        run_critic(repo, monkeypatch, "--auto-quota"), capsys.readouterr(), stub, repo
    )
    assert_retired(
        run_critic(repo, monkeypatch, "--auto-quota", "--force"),
        capsys.readouterr(),
        stub,
        repo,
    )


def test_dtrp_ar_02_an_explicit_list_is_followed_in_order_and_never_overrides_the_family_rule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-AR-02] [Tier C - Integration] Retired `run --kind critic` exits 2 even when legacy `critic_priority` is set."""
    write_settings(tmp_path, critic_priority=["claude", "agy:poolA", "codex"])
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA"])

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_an_agy_entry_outside_the_pool_is_skipped_with_a_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `run --kind critic` exits 2 before inspecting agy pool entries."""
    write_settings(tmp_path, critic_priority=["agy:poolB", "codex"])
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA"])

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


@pytest.mark.parametrize("cli", ["agy", "claude"])
def test_cli_restricts_the_candidates_to_one_entry_and_keeps_the_family_rule(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    cli: str,
) -> None:
    """[Tier C - Integration] Retired `run --kind critic --cli <provider>` exits 2 without calling any provider."""
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--cli", cli)

    assert_retired(code, capsys.readouterr(), stub, repo)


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
    """[Tier C - Integration] Retired `run --kind critic` exits 2 and writes no epic heartbeat."""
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

    assert_retired(code, capsys.readouterr(), stub, repo)
    assert writes == []


def test_dtrp_fr_01_no_eligible_provider_yields_exit_3_and_no_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-01] [Tier C - Integration] Retired `run --kind critic` exits 2 with zero calls and no record."""
    write_settings(tmp_path, priority=["claude", "kiro"])
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_fr_02_an_unparsable_reply_moves_on_to_the_next_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-02] [Tier C - Integration] Retired `run --kind critic` exits 2 before calling any provider."""
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.outputs["codex"] = "I looked at the change and have no objection.\n"

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_fr_03_a_critic_that_modifies_the_working_tree_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-03] [Tier C - Integration] Retired `run --kind critic` exits 2 before launching any callback."""
    repo = with_change(tmp_path)
    stub = make_stub()

    def append_line(cwd: Path) -> None:
        with (cwd / "src/calc.py").open("a", encoding="utf-8") as handle:
            handle.write("# added by the critic\n")

    stub.callbacks["codex"] = append_line

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_fr_04_a_dirty_tree_is_refused_before_any_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-04] [Tier C - Integration] Retired `run --kind critic` exits 2 on a dirty tree without calling providers."""
    repo = with_change(tmp_path)
    with (repo / "src/calc.py").open("a", encoding="utf-8") as handle:
        handle.write("# uncommitted edit\n")
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_dtrp_fr_07_an_exhausted_explicit_list_never_reaches_a_provider_outside_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[DTRP-FR-07] [Tier C - Integration] Retired `run --kind critic` exits 2 without inspecting quota or calling providers."""
    write_settings(tmp_path, critic_priority=["codex"])
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.low.add("codex")

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


def test_a_change_without_production_paths_needs_no_critic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `run --kind critic` exits 2 even with no production change."""
    repo = ds.make_design_repo(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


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
    """[Tier C - Integration] Retired `run --kind critic` exits 2 with an error and zero calls."""
    repo = with_change(tmp_path)
    stub = make_stub()

    code = run_critic(repo, monkeypatch, *args, base=base)

    assert_retired(code, capsys.readouterr(), stub, repo)


@pytest.mark.parametrize("subcmd", ["review-report", "critic-report"])
def test_critic_report_prints_the_gate_5_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    subcmd: str,
) -> None:
    """[Tier C - Integration] `review-report` and its `critic-report` alias print the Gate 5 block for the base ref."""
    repo = with_change(tmp_path)
    stub = make_stub(position="concerns", objection=OBJECTION)
    seed_legacy_code_record(repo, objection=OBJECTION)
    monkeypatch.chdir(repo)

    code = rer().main([subcmd, "--epic-dir", ds.EPIC, "--base", "main"])

    captured = capsys.readouterr()
    block = vint_support.load_script_module("critic_review").render_gate5_block(
        repo, ds.EPIC, "main"
    )
    assert code == 0, captured.err
    assert captured.out.splitlines() == block
    assert f"  - Strongest objection: {OBJECTION}" in block
    assert stub.calls == []


@pytest.mark.parametrize(
    ("command", "expected_err"),
    [
        pytest.param(
            ["critic-eligibility"], RETIRED_MARKER, id="critic-eligibility-retired"
        ),
        pytest.param(
            ["review-report", "--base", "main"],
            "error: epic directory not found",
            id="review-report",
        ),
        pytest.param(
            ["critic-report", "--base", "main"],
            "error: epic directory not found",
            id="critic-report",
        ),
    ],
)
def test_critic_eligibility_and_critic_report_refuse_a_missing_epic_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    command: list[str],
    expected_err: str,
) -> None:
    """[Tier C - Integration] `review-report`/`critic-report` refuse missing epics and retired `critic-eligibility` exits 2."""
    repo = with_change(tmp_path)
    stub = make_stub()
    monkeypatch.chdir(repo)

    code = rer().main([*command, "--epic-dir", "no_such_epic"])

    captured = capsys.readouterr()
    assert code == 2
    assert expected_err in captured.err
    assert captured.out == ""
    assert stub.calls == []


def test_a_candidate_skipped_before_a_record_is_not_reported_as_exhausted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
) -> None:
    """[Tier C - Integration] Retired `run --kind critic` exits 2 immediately without running candidate exhaustion."""
    repo = with_change(tmp_path)
    stub = make_stub()
    stub.low.add("codex")

    code = run_critic(repo, monkeypatch, "--auto-quota")

    assert_retired(code, capsys.readouterr(), stub, repo)


@pytest.mark.parametrize("subcmd", ["review-report", "critic-report"])
def test_critic_report_refuses_a_base_without_a_merge_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    subcmd: str,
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

    code = rer().main([subcmd, "--epic-dir", ds.EPIC, "--base", "other"])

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


@pytest.mark.parametrize("profile", ["poolA", "poolB"])
def test_cli_agy_with_a_profile_never_spends_an_account_the_critic_priority_leaves_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    profile: str,
) -> None:
    """[Tier C - Integration] Retired `run --kind critic --cli agy --profile` exits 2 without calling any provider."""
    write_settings(tmp_path, critic_priority=["agy:poolA", "codex"])
    repo = with_change(tmp_path)
    stub = make_stub(pool=["poolA", "poolB"])

    code = run_critic(repo, monkeypatch, "--cli", "agy", "--profile", profile)

    assert_retired(code, capsys.readouterr(), stub, repo)


@pytest.mark.parametrize("thinking", [(), ("--thinking-level", "medium")])
def test_a_critic_candidate_tried_after_a_failed_one_keeps_its_own_effort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    thinking: tuple[str, ...],
) -> None:
    """[Tier C - Integration] Retired `run --kind critic` exits 2 before resolving provider efforts."""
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

    code = run_critic(repo, monkeypatch, *thinking)

    assert_retired(code, capsys.readouterr(), stub, repo)

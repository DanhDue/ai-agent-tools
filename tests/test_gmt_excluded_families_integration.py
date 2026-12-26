"""One answer for the excluded families (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-04: the Gate 2 line of an epic names the reviewers and the source of each excluded family
- GMT-EC-05: the source of the design family is always named
- GMT-EC-06: a programmer family that would leave no reviewer is not excluded, and the text says so
- GMT-ST-02: the text about a load-bearing epic says what the runner does
- GMT-AR-03: the runner, the critic module and the configuration tool exclude the same families
- GMT-FR-02: exit code 3 starts with the excluded families
- GMT-FR-03: a chosen reviewer of an excluded family starts with a warning

Every configuration is a file under a temporary home, and every reviewer is a stand-in program on the `PATH`
that records its start in a file. No real agent CLI can start.
"""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import rvi_support as rs

EPIC = "demo"
DEV_CONFIG = rs.KIT / "scripts" / "dev_config.py"
ANTHROPIC = "claude-opus-5-6"
OPENAI = "gpt-6.1-sol"
FROM_HLD = f"anthropic (HLD Design model {ANTHROPIC})"
BY_PROGRAMMER = "google (programmer binding gemini-4-hydrogen-xhigh)"
HINT = "design family from the architect binding; use --epic <epic_dir> for an epic"
DROPPED = (
    "the programmer family {} is not excluded, because no provider of the priority "
    "with a known family would be left to review"
)
NONE_OUTSIDE = (
    "Cross-family review: no provider in review.provider_priority is known to be outside the '{}' "
    "design model family; a load-bearing epic falls back to a same-family reviewer with a "
    "warning, and --strict-cross-family makes it stop with exit 3 instead."
)
# A catalogue entry whose model id names no family.
MYSTERY = {"mystery": {"cli": "claude", "id": "mystery-9", "efforts": ["high"]}}
# A free quota of an agy profile.
FREE = {
    "status": "ACTIVE",
    "hasArgon": True,
    "argonWeekly": {"fraction": 0.9},
    "gemini5h": {"fraction": 0.9},
    "geminiWeekly": {"fraction": 0.9},
    "claude5h": {"fraction": 0.9},
}
# A stand-in reviewer records its start where the sandbox lets it write.
PASS = 'echo started >> "@STATE@/started"\necho "Verdict: PASS"'


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = rs.environment(tmp_path)
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, env[name])
    for name in ("AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)


def _personas(
    folder: Path,
    priority: Sequence[str],
    *,
    architect: str | None = None,
    programmer: str | None = None,
    models: dict[str, Any] | None = None,
    reviewer_models: dict[str, str] | None = None,
) -> None:
    """The personal configuration of the temporary home of `folder`; a persona without a name keeps the default."""
    overrides = {
        persona: {"model": model, "effort": "high"}
        for persona, model in (
            ("ai_architect_reviewer", architect),
            ("programmer", programmer),
        )
        if model
    }
    target = folder / "home" / ".d3nexus" / "personas.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    layer = {
        "schema_version": 1,
        "review": {
            "provider_priority": list(priority),
            "providers": {
                name: {"model": model}
                for name, model in (reviewer_models or {}).items()
            },
        },
        "overrides": overrides,
        "models": models or {},
    }
    target.write_text(json.dumps(layer), encoding="utf-8")


def _repo(
    folder: Path, design_model: str | None = ANTHROPIC, *, load_bearing: bool = False
) -> Path:
    """The ready epic `demo` with a change of `src/app.py`, the named `Design model` and, when asked, a charter."""
    repo = rs.review_repository(folder)
    if design_model is not None:
        hld = repo / ".devtool" / "epic" / EPIC / "demo.en.md"
        hld.write_text(
            hld.read_text(encoding="utf-8")
            + f"\n- **Design model**: `{design_model}`\n",
            encoding="utf-8",
        )
    if load_bearing:
        charter = repo / ".agents" / "config" / "charter.json"
        charter.parent.mkdir(parents=True)
        charter.write_text(
            json.dumps(
                {"schema_version": 1, "tier": "oss", "load_bearing_paths": ["src/**"]}
            ),
            encoding="utf-8",
        )
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    rs.git(repo, "add", "-A")
    rs.git(repo, "commit", "-q", "-m", "change")
    return repo


def _env(folder: Path, bin_dir: Path) -> dict[str, str]:
    return rs.environment(
        folder,
        PATH=str(bin_dir),
        ANTIGRAVITY_PROFILE="",
        D3NEXUS_LOCK_DIR=str(folder / "locks"),
        D3NEXUS_WORKER_DIR=str(folder / "workers"),
    )


def _review(
    folder: Path,
    repo: Path,
    bin_dir: Path,
    *args: str,
    kind: str = "code",
    errors: Path | None = None,
    epic: str | None = EPIC,
) -> subprocess.CompletedProcess[str]:
    """One run of the review runner for the epic `demo`; with `errors` its stderr goes into that file."""
    command = [
        sys.executable,
        str(rs.REVIEW_SCRIPT),
        "run",
        "--kind",
        kind,
        *(("--epic-dir", epic) if epic else ()),
        "--base",
        "main",
        *args,
    ]
    with open(errors or folder / "stderr.log", "w", encoding="utf-8") as stream:
        done = subprocess.run(
            command,
            cwd=repo,
            env=_env(folder, bin_dir),
            stdout=subprocess.PIPE,
            stderr=stream,
            text=True,
            timeout=240,
            check=False,
        )
    done.stderr = Path(stream.name).read_text(encoding="utf-8")
    return done


def _dev_config(
    folder: Path, repo: Path, *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DEV_CONFIG), *args],
        cwd=repo,
        env=_env(folder, rs.stub_bin(folder, {})),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _text(folder: Path, repo: Path, *args: str) -> list[str]:
    done = _dev_config(folder, repo, *args)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def _json(folder: Path, repo: Path, *args: str) -> dict[str, Any]:
    done = _dev_config(folder, repo, *args, "--json")
    assert done.returncode == 0, done.stderr
    payload: dict[str, Any] = json.loads(done.stdout)
    return payload


def _starts(folder: Path, provider: str) -> int:
    log = rs.state_folder(folder / "home", provider) / "started"
    return len(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else 0


def _items(stderr: str) -> list[str]:
    """The items of the list that exit code 3 prints."""
    return [line[4:] for line in stderr.splitlines() if line.startswith("  - ")]


def _families(entries: list[dict[str, Any]]) -> set[str]:
    return {entry["family"] for entry in entries}


def test_gmt_hp_04_the_gate_2_line_of_an_epic_names_the_reviewers_and_the_source_of_each_excluded_family(
    tmp_path: Path,
) -> None:
    """[GMT-HP-04] [Tier C - Integration] the Gate 2 line of an epic names the reviewers and the source of each excluded family."""
    _personas(tmp_path, ("claude", "codex", "kiro", "agy"), architect="codex-gpt")
    repo = _repo(tmp_path)

    for command in (("review",), ("review", "status")):
        lines = _text(tmp_path, repo, *command, "--epic", EPIC)

        at = lines.index(
            "Cross-family review eligible: codex, agy "
            "(design family: anthropic; priority: claude, codex, kiro, agy)"
        )
        assert lines[at + 1 : at + 3] == [
            f"Excluded families: {FROM_HLD}",
            f"Code review: excluded families: {FROM_HLD}, {BY_PROGRAMMER}; eligible: codex",
        ]
        assert HINT not in lines

    payload = _json(tmp_path, repo, "review", "--epic", EPIC)
    from_hld = {"family": "anthropic", "sources": [f"HLD Design model {ANTHROPIC}"]}
    assert payload["cross_family_review"] == {
        "design_family": "anthropic",
        "eligible": ["codex", "agy"],
        "provider_priority": ["claude", "codex", "kiro", "agy"],
        "source": "global",
        "design_family_source": "hld",
        "excluded_families": [from_hld],
        "code_review": {
            "excluded_families": [
                from_hld,
                {
                    "family": "google",
                    "sources": ["programmer binding gemini-4-hydrogen-xhigh"],
                },
            ],
            "eligible": ["codex"],
            "dropped_family": None,
        },
    }


def test_gmt_ec_05_the_source_of_the_design_family_is_always_named(
    tmp_path: Path,
) -> None:
    """[GMT-EC-05] [Tier C - Integration] the source of the design family is always named."""
    priority = ("claude", "codex", "agy")
    _personas(tmp_path, priority, architect="codex-gpt")
    with_model = _repo(tmp_path / "with")
    without_line = _repo(tmp_path / "without", design_model=None)
    (with_model / ".devtool" / "epic" / "bare").mkdir()
    from_binding = f"openai (architect binding {OPENAI})"
    cases = (
        (with_model, EPIC, FROM_HLD, "hld"),
        (without_line, EPIC, from_binding, "binding"),
        (with_model, "bare", from_binding, "binding"),
    )

    for repo, epic, excluded, source in cases:
        lines = _text(tmp_path, repo, "review", "--epic", epic)
        assert f"Excluded families: {excluded}" in lines, (epic, lines)
        payload = _json(tmp_path, repo, "review", "--epic", epic)
        assert payload["cross_family_review"]["design_family_source"] == source, epic

    lines = _text(tmp_path, with_model, "review")
    today = (
        "Cross-family review eligible: claude, agy "
        "(design family: openai; priority: claude, codex, agy)"
    )
    assert lines[lines.index(today) + 1] == HINT
    assert not any(line.startswith("Excluded families:") for line in lines)

    other = tmp_path / "unknown"
    _personas(other, priority, architect="mystery", models=MYSTERY)
    for name, design_model, no_family in (
        ("hld", "mystery-8, mystery-7", "HLD Design model mystery-8, mystery-7"),
        ("binding", None, "architect binding mystery-9"),
    ):
        repo = _repo(other / name, design_model)
        lines = _text(other, repo, "review", "--epic", EPIC)
        expected = f"Excluded families: none (no known family for {no_family})"
        assert expected in lines, (name, lines)

    for name in ("absent", "..", ""):
        done = _dev_config(tmp_path, with_model, "review", "--epic", name)
        assert done.returncode == 1, (name, done.stdout)
        assert f"Error: no epic folder .devtool/epic/{name}\n" == done.stderr


def test_gmt_ec_06_a_programmer_family_that_would_leave_no_reviewer_is_not_excluded_and_the_text_says_so(
    tmp_path: Path,
) -> None:
    """[GMT-EC-06] [Tier C - Integration] a programmer family that would leave no reviewer is not excluded, and the text says so."""
    _personas(tmp_path, ("claude", "codex"), programmer="codex-gpt")
    repo = _repo(tmp_path)

    lines = _text(tmp_path, repo, "review", "--epic", EPIC)
    assert f"Excluded families: {FROM_HLD}" in lines
    assert lines.count(DROPPED.format("openai")) == 1
    assert not any(line.startswith("Code review:") for line in lines)
    code = _json(tmp_path, repo, "review", "--epic", EPIC)["cross_family_review"][
        "code_review"
    ]
    assert _families(code["excluded_families"]) == {"anthropic"}
    assert (code["eligible"], code["dropped_family"]) == (["codex"], "openai")

    stopped = _review(tmp_path, repo, rs.stub_bin(tmp_path, {}), "--auto-quota")
    assert stopped.returncode == 3, stopped.stderr
    assert _items(stopped.stderr)[0] == f"excluded families: {FROM_HLD}"
    assert stopped.stderr.splitlines().count(f"note: {DROPPED.format('openai')}") == 1

    done = _review(
        tmp_path, repo, rs.stub_bin(tmp_path, {"codex": PASS}), "--auto-quota"
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines().count(f"note: {DROPPED.format('openai')}") == 1
    assert "- **Family**: openai\n" in rs.record(repo)

    # The priority holds one provider and the reviewer is another one: the sentence speaks of the priority.
    other = tmp_path / "chosen"
    _personas(other, ("claude",))
    repo = _repo(other)
    done = _review(other, repo, rs.stub_bin(other, {"codex": PASS}), "--cli", "codex")
    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines().count(f"note: {DROPPED.format('google')}") == 1
    assert _starts(other, "codex") == 1


def test_gmt_st_02_the_text_about_a_load_bearing_epic_says_what_the_runner_does(
    tmp_path: Path,
) -> None:
    """[GMT-ST-02] [Tier C - Integration] the text about a load-bearing epic says what the runner does."""
    for strict in (False, True):
        folder = tmp_path / ("strict" if strict else "plain")
        _personas(folder, ("codex",))
        repo = _repo(folder, OPENAI, load_bearing=True)
        bin_dir = rs.stub_bin(folder, {"codex": PASS})

        done = _review(
            folder,
            repo,
            bin_dir,
            "--auto-quota",
            *(["--strict-cross-family"] if strict else []),
        )

        if strict:
            assert done.returncode == 3, done.stderr
            assert _items(done.stderr) == [
                f"excluded families: openai (HLD Design model {OPENAI})",
                "codex/default: SKIPPED (same-family 'openai' fallback forbidden on load-bearing epic)",
            ]
            assert _starts(folder, "codex") == 0
        else:
            assert done.returncode == 0, done.stderr
            assert (
                "exhausted on load-bearing epic; falling back to same-family"
                in done.stderr
            )
            assert _starts(folder, "codex") == 1

    warnings = _json(folder, repo, "review", "--epic", EPIC)["warnings"]
    assert NONE_OUTSIDE.format("openai") in warnings

    # One provider of the design family and one of an unknown family: neither sentence speaks for the second one.
    folder = tmp_path / "mixed"
    _personas(folder, ("claude", "codex"), reviewer_models={"codex": "mystery-9"})
    repo = _repo(folder)
    shown = _json(folder, repo, "review", "--epic", EPIC)
    cross = [
        line for line in shown["warnings"] if line.startswith("Cross-family review:")
    ]
    assert cross == [NONE_OUTSIDE.format("anthropic")]
    done = _review(folder, repo, rs.stub_bin(folder, {"codex": PASS}), "--cli", "codex")
    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines().count(f"note: {DROPPED.format('google')}") == 1
    assert _starts(folder, "codex") == 1

    # No provider of the priority has a known family: --auto-quota starts nobody, also without a charter.
    providers = ("claude", "codex", "kiro", "agy")
    folder = tmp_path / "no_family"
    _personas(folder, providers, reviewer_models=dict.fromkeys(providers, "mystery-9"))
    repo = _repo(folder)
    done = _review(
        folder,
        repo,
        rs.stub_bin(folder, {"claude": PASS, "codex": PASS}),
        "--auto-quota",
    )
    assert done.returncode == 3, done.stderr
    assert (_starts(folder, "claude"), _starts(folder, "codex")) == (0, 0)
    assert _items(done.stderr)[1:] == [
        f"{name}/default: SKIPPED (model 'mystery-9' has unknown model family)"
        for name in providers
    ]
    nobody = (
        "Cross-family review: no provider in review.provider_priority has a known model family, "
        "so --auto-quota finds no reviewer and stops with exit 3."
    )
    for command in (("review", "--epic", EPIC), ("status",)):
        warnings = _json(folder, repo, *command)["warnings"]
        cross = [line for line in warnings if line.startswith("Cross-family review:")]
        assert cross == [nobody], command

    # A design without a known family: the runner treats every provider of a design review as same-family.
    folder = tmp_path / "no_design"
    _personas(folder, ("codex", "claude"), architect="mystery", models=MYSTERY)
    repo = _repo(folder, "mystery-8")
    (repo / "docs").mkdir()
    (repo / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")
    rs.git(repo, "add", "-A")
    rs.git(repo, "commit", "-q", "-m", "note")
    done = _review(
        folder,
        repo,
        rs.stub_bin(folder, {"codex": PASS}),
        "--auto-quota",
        "--doc",
        "docs/note.md",
        kind="principal",
        epic=None,
    )
    assert done.returncode == 0, done.stderr
    assert "falling back to same-family codex/default (openai)" in done.stderr
    unknown = (
        "Cross-family review: the design model has no known family, "
        "so no provider counts as cross-family for a design review."
    )
    for command in (("review",), ("review", "--epic", EPIC), ("status",)):
        warnings = _json(folder, repo, *command)["warnings"]
        cross = [line for line in warnings if line.startswith("Cross-family review:")]
        assert cross == [unknown], command


def test_gmt_ar_03_the_runner_the_critic_module_and_the_configuration_tool_exclude_the_same_families(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-AR-03] [Tier C - Integration] the runner, the critic module and the configuration tool exclude the same families."""
    for path in (rs.KIT / "scripts", rs.DEV_SCRIPTS):
        monkeypatch.syspath_prepend(str(path))
    rer: ModuleType = importlib.import_module("run_external_review")
    critic: ModuleType = importlib.import_module("critic_review")
    # design model of the HLD, architect, programmer, excluded for a design review and for a code review
    cases = (
        (ANTHROPIC, None, None, {"anthropic"}, {"anthropic", "google"}),
        (ANTHROPIC, None, "codex-gpt", {"anthropic"}, {"anthropic"}),
        (None, "codex-gpt", None, {"openai"}, {"openai", "google"}),
        (None, "claude-opus", "codex-gpt", {"anthropic"}, {"anthropic"}),
    )

    for number, (design, architect, programmer, for_design, for_code) in enumerate(
        cases
    ):
        folder = tmp_path / str(number)
        home = folder / "home"
        _personas(
            folder, ("claude", "codex"), architect=architect, programmer=programmer
        )
        repo = _repo(folder, design)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("REAL_HOME", str(home))
        epic = repo / ".devtool" / "epic" / EPIC
        hld_text = (epic / "demo.en.md").read_text(encoding="utf-8")

        for kind, expected in (("principal", for_design), ("code", for_code)):
            args = argparse.Namespace(
                auto_quota=True,
                cli=None,
                model=None,
                thinking_level=None,
                provider_priority=None,
                epic_dir=EPIC,
            )
            rer._resolve_candidate_providers(repo, args, kind, home)
            assert set(args._candidate_partition["excluded_fams"]) == expected, (
                number,
                kind,
            )

        assert set(critic.excluded_review_families(repo, hld_text)) == for_code, number
        head = rs.git(repo, "rev-parse", "HEAD")
        for family in ("anthropic", "openai", "google"):
            (epic / "review_results.md").write_text(
                "## Round 1\n\n- **Status**: completed\n"
                f"- **SHA**: {head}\n- **CLI**: codex\n- **Family**: {family}\n"
                "- **Position**: approve\n",
                encoding="utf-8",
            )
            _line, codes, _details = critic.evaluate_review_record(
                repo, EPIC, rs.git(repo, "merge-base", "main", "HEAD")
            )
            assert ("same-family-review" in codes) == (family in for_code), (
                number,
                family,
            )
        (epic / "review_results.md").unlink()

        found = _json(folder, repo, "review", "--epic", EPIC)["cross_family_review"]
        assert _families(found["excluded_families"]) == for_design, number
        assert _families(found["code_review"]["excluded_families"]) == for_code, number


def test_gmt_fr_02_exit_code_3_starts_with_the_excluded_families(
    tmp_path: Path,
) -> None:
    """[GMT-FR-02] [Tier C - Integration] exit code 3 starts with the excluded families."""
    _personas(tmp_path, ("claude", "codex"))
    repo = _repo(tmp_path)
    nobody = rs.stub_bin(tmp_path / "none", {})

    for kind, excluded in (
        ("principal", FROM_HLD),
        ("code", f"{FROM_HLD}, {BY_PROGRAMMER}"),
    ):
        done = _review(tmp_path, repo, nobody, "--auto-quota", kind=kind)
        assert done.returncode == 3, (kind, done.stderr)
        assert _items(done.stderr) == [
            f"excluded families: {excluded}",
            "codex/default: SKIPPED (binary not found on PATH)",
            "claude/default: SKIPPED (binary not found on PATH)",
        ], kind

    # A reviewer that passes the preflight and fails at run time: the walk prints the same list.
    refused = 'echo "You have hit your usage limit." >&2\nexit 1'
    done = _review(
        tmp_path, repo, rs.stub_bin(tmp_path, {"codex": refused}), "--auto-quota"
    )
    assert done.returncode == 3, done.stderr
    items = _items(done.stderr)
    assert items[0] == f"excluded families: {FROM_HLD}, {BY_PROGRAMMER}", items
    assert items[1].startswith("codex/default: "), items

    # The list is not part of the ledger, so no record holds it.
    done = _review(
        tmp_path, repo, rs.stub_bin(tmp_path, {"codex": PASS}), "--auto-quota"
    )
    assert done.returncode == 0, done.stderr
    text = rs.record(repo)
    assert "- **Skipped**: " in text
    assert "excluded families" not in text


@rs.needs_sandbox
def test_gmt_fr_03_a_chosen_reviewer_of_an_excluded_family_starts_with_a_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[GMT-FR-03] [Tier C - Integration] a chosen reviewer of an excluded family starts with a warning."""
    warning = (
        f"warning: claude is of the excluded family anthropic (HLD Design model {ANTHROPIC}); "
        "the review is recorded as (same-family)"
    )
    folder = tmp_path / "claude"
    _personas(folder, ("claude", "codex"))
    repo = _repo(folder)
    errors = folder / "errors.log"
    seen = f'cat "{errors}" > "@STATE@/seen_at_start"\n'
    bin_dir = rs.stub_bin(folder, {"claude": seen + PASS, "codex": PASS})

    # With --cli, and then without it, when the runner uses the provider of the last round again.
    for number, args in enumerate((("--cli", "claude"), ()), start=1):
        done = _review(folder, repo, bin_dir, *args, errors=errors)
        assert done.returncode == 0, done.stderr
        at_start = rs.state_folder(folder / "home", "claude") / "seen_at_start"
        assert warning in at_start.read_text(encoding="utf-8").splitlines()
        assert done.stderr.splitlines().count(warning) == 1
        assert _starts(folder, "claude") == number
        assert "- **Family**: anthropic (same-family)\n" in rs.record(repo)
        rs.git(repo, "add", "-A")
        rs.git(repo, "commit", "-q", "-m", "record")

    for name, args, family in (
        ("codex", ("--cli", "codex"), "openai"),
        (
            "unknown",
            ("--cli", "codex", "--model", "mystery-9"),
            "unknown (same-family)",
        ),
    ):
        other = tmp_path / name
        _personas(other, ("claude", "codex"))
        repo = _repo(other)
        done = _review(other, repo, rs.stub_bin(other, {"codex": PASS}), *args)
        assert done.returncode == 0, done.stderr
        assert "of the excluded family" not in done.stderr, name
        assert f"- **Family**: {family}\n" in rs.record(repo)

    # A review without an epic writes no record, so its warning names none.
    other = tmp_path / "no_epic"
    _personas(other, ("claude", "codex"), architect="claude-opus")
    repo = _repo(other)
    (repo / "docs").mkdir()
    (repo / "docs" / "note.md").write_text("# Note\n", encoding="utf-8")
    rs.git(repo, "add", "-A")
    rs.git(repo, "commit", "-q", "-m", "note")
    bin_dir = rs.stub_bin(other, {"claude": PASS})
    plain = (
        "warning: claude is of the excluded family anthropic (architect binding opus)"
    )
    for kind, args in (("code", ()), ("principal", ("--doc", "docs/note.md"))):
        done = _review(
            other, repo, bin_dir, "--cli", "claude", *args, kind=kind, epic=None
        )
        assert done.returncode == 0, (kind, done.stderr)
        assert done.stderr.splitlines().count(plain) == 1, (kind, done.stderr)

    # The first profile of agy hits a limit and the second one reviews: one warning.
    other = tmp_path / "pool"
    _personas(other, ("claude", "codex"))
    repo = _repo(other, "gemini-4-neon-xhigh")
    home = other / "home"
    pool = [{"profile": "one", "priority": 1}, {"profile": "two", "priority": 2}]
    (home / ".d3nexus" / "agy_profiles.json").write_text(
        json.dumps({"schema_version": 1, "pool": pool}), encoding="utf-8"
    )
    for path in (rs.KIT / "scripts", rs.DEV_SCRIPTS):
        monkeypatch.syspath_prepend(str(path))
    rer: ModuleType = importlib.import_module("run_external_review")
    started: list[int] = []

    def launch(*_args: Any, **_kwargs: Any) -> tuple[int, str, str]:
        started.append(1)
        if len(started) == 1:
            return 1, "", "You have hit your usage limit.\n"
        return 0, "Verdict: PASS\n", ""

    monkeypatch.setattr(rer, "_launcher_override", launch)
    monkeypatch.setattr(rer, "_binary_resolver_override", lambda cli: f"/none/{cli}")
    monkeypatch.setattr(rer, "_preflight_override", lambda: True)
    monkeypatch.setattr(rer, "_resident_probe_override", lambda _profile: False)
    monkeypatch.setattr(rer, "_quota_fetcher_override", lambda *_args: FREE)
    for name, value in _env(other, rs.stub_bin(other, {})).items():
        if name in ("HOME", "REAL_HOME", "PATH") or name.startswith("D3NEXUS_"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(repo)
    capsys.readouterr()

    code = rer.main(
        ["run", "--kind", "code", "--epic-dir", EPIC, "--base", "main", "--cli", "agy"]
    )

    errors_text = capsys.readouterr().err
    assert (code, len(started)) == (0, 2), errors_text
    once = (
        "warning: agy is of the excluded family google "
        "(HLD Design model gemini-4-neon-xhigh; programmer binding gemini-4-hydrogen-xhigh); "
        "the review is recorded as (same-family)"
    )
    assert errors_text.splitlines().count(once) == 1, errors_text

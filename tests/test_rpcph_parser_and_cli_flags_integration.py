"""Tier C integration tests for Task 01: core parser hardening, builtin guard, kit-CLI flag validator.

Covers: RPCPH-HP-01, RPCPH-EC-01, RPCPH-ST-01, RPCPH-AR-01, RPCPH-FR-01
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
CHECK_TASK_CONTRACT = IMPL_SCRIPTS / "check_task_contract.py"

if str(IMPL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(IMPL_SCRIPTS))

import check_task_contract as ctc  # noqa: E402
import task_contract as tc  # noqa: E402
from test_check_task_contract import (  # noqa: E402
    EPIC,
    GREEN,
    RED,
    TIER_B,
    TIER_C,
    HLD,
    task_text,
)

KIT_BDD_SCRIPT = (
    "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py"
)
STATE_EXCLUDED = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
    ".tmp-*",
)


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _task(root: Path, name: str, **kwargs: str) -> Path:
    return _write(root, f"{EPIC}/task_{name}.md", task_text(**kwargs))


def _design(
    root: Path, *tasks: Path, verbose: bool = False
) -> subprocess.CompletedProcess[str]:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "base")
    flags = ["--design", "--verbose"] if verbose else ["--design"]
    return subprocess.run(
        [
            sys.executable,
            str(CHECK_TASK_CONTRACT),
            *flags,
            "--hld",
            f"{EPIC}/demo.md",
            "--tasks",
            *[str(task.relative_to(root)) for task in tasks],
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def _output(done: subprocess.CompletedProcess[str]) -> str:
    return done.stdout + done.stderr


def _snapshot_state(state_dir: Path) -> dict[str, str]:
    """Content hashes of the live `.devtool/state/` store, minus its volatile lock/tmp files."""
    if not state_dir.is_dir():
        return {}
    return {
        path.relative_to(state_dir).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sorted(state_dir.rglob("*"))
        if path.is_file()
        and not any(fnmatch.fnmatch(path.name, glob) for glob in STATE_EXCLUDED)
    }


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "demo@example.com")
    _git(root, "config", "user.name", "Demo")
    _write(root, ".gitignore", "build/\n")
    _write(root, "tool.py", "print('x')\n")
    _write(root, "README.md", "demo\n")
    _write(root, f"{EPIC}/demo.md", HLD)
    return root


def test_rpcph_hp_01_program_of_builtin_and_wrapper_strip(repo: Path) -> None:
    """[RPCPH-HP-01] `test` is no program, and non-uv launchers satisfy the registered Python capabilities."""
    _write(repo, "test/sample_test.py", "def test_ok() -> None: ...\n")
    _write(repo, "scripts/tool.py", "print('tool')\n")
    _write(repo, "src/app.py", "print('app')\n")
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "lint": ["uv", "run", "ruff", "check"],
            "type_check": ["uv", "run", "mypy", "--strict"],
        },
    }
    _write(repo, ".agents/quality/python-quality.json", json.dumps(manifest))
    rows = (
        "| V1 | RED | `python3 scripts/tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 scripts/tool.py green` | exit 0 | — |\n"
        '| V3 | REGRESSION | `test -z "$(git status --porcelain)"` | exit 0 | — |\n'
        "| V4 | TIER-B | `$VENV/bin/ruff check src/app.py` | exit 0 | — |\n"
        "| V5 | TIER-B | `python3 -m mypy --strict src/app.py` | exit 0 | — |\n"
        "| V6 | TIER-C | `python3 scripts/tool.py int --out=build/out.xml` | exit 0; results build/out.xml | — |\n"
    )
    task = _task(repo, "1_hp", allowed="- `src/app.py`", rows=rows)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    state_dir = REPO_ROOT / ".devtool" / "state"
    before = _snapshot_state(state_dir)

    assert tc.program_of('test -z "$(git status --porcelain)"', repo) is None
    assert tc.program_of("python3 scripts/tool.py", repo) == "scripts/tool.py"
    done = _design(repo, task, verbose=True)

    assert done.returncode == 0, _output(done)
    implicit = next(
        line
        for line in done.stdout.splitlines()
        if line.startswith("Implicit protected paths:")
    )
    assert implicit.startswith("Implicit protected paths: scripts/tool.py (")
    assert "test" not in implicit.replace("task_1_hp", "")
    assert "Result: 0 problems" in done.stdout
    assert _snapshot_state(state_dir) == before


def test_rpcph_hp_01_strip_command_wrappers_normalises_launchers() -> None:
    """[RPCPH-HP-01] Every launcher spelling reduces to the canonical tool, subcommand and flags."""
    strip = ctc._strip_command_wrappers
    assert strip(["uv", "run", "ruff", "check", "."]) == ["ruff", "check", "."]
    assert strip(["poetry", "run", "mypy", "--strict"]) == ["mypy", "--strict"]
    assert strip(["env", "A=1", "B=2", "ruff", "check"]) == ["ruff", "check"]
    assert strip(["$VENV/bin/ruff", "check"]) == ["ruff", "check"]
    assert strip(["/usr/bin/python3", "-m", "mypy", "src"]) == ["mypy", "src"]
    assert strip(["uv", "run", "python", "-m", "ruff", "check"]) == ["ruff", "check"]
    assert strip(["pytest", "-q"]) == ["pytest", "-q"]


def test_rpcph_hp_01_python_cap_does_not_match_a_different_directory() -> None:
    """[RPCPH-HP-01] Launcher-agnostic matching still keeps a monorepo `--directory` scope intact."""
    cap = ["uv", "run", "--directory", "pkg/a", "ruff", "check"]
    match = ctc._matches_python_cap
    kwargs: dict[str, Any] = {
        "allowed_py": ["src/app.py"],
        "allow_historical_prefix": True,
    }
    assert match(cap, "$VENV/bin/ruff check src/app.py", **kwargs) is False
    assert (
        match(cap, "uv run --directory pkg/b ruff check src/app.py", **kwargs) is False
    )
    assert match(cap, "uv run --directory pkg/a ruff check src/app.py", **kwargs)


def test_rpcph_hp_01_bare_path_resolved_tool_is_still_a_wrong_runner() -> None:
    """[RPCPH-HP-01] Only a launcher- or path-qualified tool matches; a bare `ruff` on PATH does not."""
    cap = ["uv", "run", "ruff", "check"]
    kwargs: dict[str, Any] = {
        "allowed_py": ["src/app.py"],
        "allow_historical_prefix": False,
    }
    assert ctc._matches_python_cap(cap, "ruff check src/app.py", **kwargs) is False
    for command in (
        "uv run ruff check src/app.py",
        "$VENV/bin/ruff check src/app.py",
        "env A=1 .venv/bin/ruff check src/app.py",
        "python3 -m ruff check src/app.py",
    ):
        assert ctc._matches_python_cap(cap, command, **kwargs) is True, command


def test_rpcph_ec_01_inline_code_new_dirs_and_task_evidence(repo: Path) -> None:
    """[RPCPH-EC-01] `-c` payloads are not paths, `(new)` globs ground row paths, and `task_*` evidence counts."""
    evidence = ".devtool/epic/demo/evidence/task_01_proof.txt"
    rows = (
        RED
        + "| V2 | GREEN | `python3 -c \"import sys; print('a/b/c')\"` | exit 0 | — |\n"
        + TIER_B
        + "| V5 | TIER-C | `python3 tool.py packages/new_pkg/lib/src/core.py"
        + f" --evidence={evidence} --out=build/out.xml`"
        + " | exit 0; results build/out.xml | — |\n"
        + "| V6 | REGRESSION | `python3 tool.py packages/new_pkg/docs/extra.py` | exit 0 | — |\n"
    )
    allowed = (
        "- `tool.py`\n"
        "- `packages/new_pkg` (new)\n"
        "- `packages/new_pkg/lib/src/core.py` (new)\n"
        "- `packages/new_pkg/**` (new) — package sources"
    )
    task = _task(
        repo, "1_ec", allowed=allowed, rows=rows, evidence=f"- `{evidence}` (new)"
    )
    done = _design(repo, task)

    assert done.returncode == 0, _output(done)
    assert "Result: 0 problems" in done.stdout
    assert "a/b/c" not in _output(done)


def test_rpcph_ec_01_task_evidence_is_claimed_like_any_other_evidence(
    repo: Path,
) -> None:
    """[RPCPH-EC-01] Two tasks cannot both claim the same `task_*` evidence file as `(new)`."""
    claim = "- `.devtool/epic/demo/evidence/task_01_proof.txt` (new)"
    first = _task(repo, "1_ev", evidence=claim)
    second = _task(repo, "2_ev", evidence=claim)
    done = _design(repo, first, second)

    assert done.returncode == 1, _output(done)
    assert (
        "duplicate (new) claim for .devtool/epic/demo/evidence/task_01_proof.txt"
        in (done.stdout)
    )


def test_rpcph_ec_01_ungrounded_sibling_new_dirs_do_not_witness_each_other(
    repo: Path,
) -> None:
    """[RPCPH-EC-01] Two ungrounded `(new)` siblings, and a lone deep file, still fail the parent check."""
    allowed = (
        "- `tool.py`\n"
        "- `deep/er/est/a` (new)\n"
        "- `deep/er/est/b` (new)\n"
        "- `deep/er/est/x.py` (new)"
    )
    task = _task(repo, "1_deep", allowed=allowed)
    done = _design(repo, task)

    assert done.returncode == 1, _output(done)
    for entry in ("deep/er/est/a", "deep/er/est/b", "deep/er/est/x.py"):
        assert f"{entry} (new) has no parent or grandparent directory" in done.stdout


def test_rpcph_ec_01_grounded_new_dir_does_not_ground_a_distant_sibling(
    repo: Path,
) -> None:
    """[RPCPH-EC-01] A grounded `(new)` package grounds only its own descendants."""
    allowed = (
        "- `tool.py`\n"
        "- `packages/new_pkg` (new)\n"
        "- `packages/new_pkg/lib/src/core.py` (new)\n"
        "- `elsewhere/deep/er/est/x.py` (new)"
    )
    task = _task(repo, "1_scope", allowed=allowed)
    done = _design(repo, task)

    assert done.returncode == 1, _output(done)
    assert (
        "elsewhere/deep/er/est/x.py (new) has no parent or grandparent directory"
        in done.stdout
    )
    assert "packages/new_pkg" not in done.stdout


def test_rpcph_st_01_kit_flags_in_rows_and_decisions_prose(repo: Path) -> None:
    """[RPCPH-ST-01] Valid `--flag` options pass in Verification rows and in Decisions code."""
    _write(repo, ".devtool/epic/demo/bdd_scenarios.md", "# Scenarios\n")
    _write(repo, "tests/test_demo.py", "def test_demo() -> None: ...\n")
    rows = (
        RED
        + GREEN
        + TIER_B
        + "| V5 | TIER-C | `python3 "
        + KIT_BDD_SCRIPT
        + " tests --scenarios .devtool/epic/demo/bdd_scenarios.md --roots tests/` | exit 0 | — |\n"
    )
    decisions = (
        "- Dispatch with `python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch "
        "--persona programmer --mode write --role orchestrator`.\n"
        "- Acknowledge with:\n\n```bash\n"
        "python3 $D3NEXUS_KIT/skills/sync-shared-contracts/resources/scripts/sync_contracts.py "
        "ack --repo-root . --all-rfcs\n```\n"
    )
    task = _task(repo, "1_st", rows=rows, decisions=decisions)
    done = _design(repo, task)

    assert done.returncode == 0, _output(done)
    assert "Result: 0 problems" in done.stdout


@pytest.mark.parametrize(
    ("decisions", "needle"),
    [
        (
            "- Run `python3 $D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py "
            "tests --scenarios s.md --roots tests/ --tasks foo.md`.\n",
            "--tasks",
        ),
        (
            "- Run `python3 $D3NEXUS_KIT/scripts/dev_config.py --no-such-root dispatch --persona p`.\n",
            "--no-such-root",
        ),
    ],
)
def test_rpcph_st_01_cross_subcommand_and_root_flags_are_rejected(
    repo: Path, decisions: str, needle: str
) -> None:
    """[RPCPH-ST-01] Options are checked against the parser level they appear under."""
    done = _design(repo, _task(repo, "1_xs", decisions=decisions))

    assert done.returncode == 1, _output(done)
    assert needle in done.stdout


def test_rpcph_st_01_help_placeholders_and_option_terminator_pass(
    repo: Path,
) -> None:
    """[RPCPH-ST-01] `--help`, `<placeholder>` tokens and anything after `--` are not unknown flags."""
    decisions = (
        "- Read `python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch --help` first.\n"
        "- Shape: `python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch --persona <name> --role <role>`.\n"
        "- Forward: `python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch --persona p -- --not-a-flag`.\n"
        "- Unresolvable: `python3 scripts/not_a_kit_script.py --whatever`.\n"
    )
    done = _design(repo, _task(repo, "1_help", decisions=decisions))

    assert done.returncode == 0, _output(done)


PARENTS_AND_HELPERS_SCRIPT = """\
import argparse


def add_common(parser):
    parser.add_argument("--common")


def build():
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--shared", action="store_true")
    parser = argparse.ArgumentParser()
    add_common(parser)
    subs = parser.add_subparsers(dest="cmd")
    run = subs.add_parser("run", aliases=["go"], parents=[shared])
    run.add_argument("--fast", "-f")
    run.add_mutually_exclusive_group().add_argument("--grouped")
    return parser


if __name__ == "__main__":
    build().parse_args()
"""

DYNAMIC_SCRIPT = """\
import argparse

parser = argparse.ArgumentParser()
for name in ("--a", "--b"):
    parser.add_argument(name)
parser.parse_args()
"""


def test_rpcph_st_01_argparse_model_follows_parents_helpers_and_levels(
    tmp_path: Path,
) -> None:
    """[RPCPH-ST-01] Root options, per-subcommand options and `parents=` are modelled per parser level."""
    script = _write(tmp_path, "cli.py", PARENTS_AND_HELPERS_SCRIPT)
    model = ctc._argparse_model(str(script))

    assert model is not None
    assert "--common" in model.options
    assert set(model.children) == {"run", "go"}
    assert model.children["run"].options >= {"--shared", "--fast", "-f", "--grouped"}
    unknown = ctc._unknown_options
    assert unknown(model, ["--common", "c", "run", "--shared", "--fast", "x"]) == []
    assert unknown(model, ["run", "--help", "--grouped=1"]) == []
    assert unknown(model, ["run", "--shared", "--nope"]) == [("--nope", "run")]
    assert unknown(model, ["go", "--common"]) == [("--common", "go")]
    assert unknown(model, ["--nope", "run"]) == [("--nope", "")]


def test_rpcph_st_01_argparse_model_skips_what_it_cannot_judge(
    tmp_path: Path,
) -> None:
    """[RPCPH-ST-01] Dynamic options, unparseable and absent scripts are skipped, never guessed at."""
    dynamic = ctc._argparse_model(str(_write(tmp_path, "dyn.py", DYNAMIC_SCRIPT)))
    assert dynamic is not None and dynamic.opaque
    assert ctc._unknown_options(dynamic, ["--anything"]) == []
    assert ctc._argparse_model(str(_write(tmp_path, "bad.py", "def (:\n"))) is None
    assert ctc._argparse_model(str(tmp_path / "missing.py")) is None
    assert ctc._argparse_model(str(_write(tmp_path, "plain.py", "x = 1\n"))) is None


def test_rpcph_ar_01_program_of_never_resolves_directory_or_builtin(
    repo: Path,
) -> None:
    """[RPCPH-AR-01] Tracked `test/`, `set/` and `true/` directories never become implicit protected paths."""
    for directory in ("test", "set", "true"):
        _write(repo, f"{directory}/inner.txt", "data\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "dirs")
    for command in ("test -f README.md", "[ -f README.md ]", "set -e", "true"):
        assert tc.program_of(command, repo) is None, command

    rows = (
        "| V1 | RED | `test -f README.md` | exit 1 | — |\n"
        "| V2 | GREEN | `[ -f README.md ]` | exit 0 | — |\n"
        "| V3 | REGRESSION | `set -e` | exit 0 | — |\n"
        "| V4 | REGRESSION | `true` | exit 0 | — |\n"
        "| V5 | TIER-C | `echo int --out=build/out.xml` | exit 0; results build/out.xml | — |\n"
    )
    task = _task(repo, "1_ar", allowed="- `README.md`", rows=rows)
    done = _design(repo, task, verbose=True)

    assert done.returncode == 0, _output(done)
    assert "Implicit protected paths: none" in done.stdout


def test_rpcph_ar_01_deleted_tracked_program_still_resolves(repo: Path) -> None:
    """[RPCPH-AR-01] Only directories are excluded; a tracked program deleted from disk stays protected."""
    _write(repo, "scripts/gone.py", "print('x')\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "program")
    (repo / "scripts" / "gone.py").unlink()

    assert tc.program_of("python3 scripts/gone.py", repo) == "scripts/gone.py"


def test_rpcph_fr_01_rejects_unparseable_allowed_bullet(repo: Path) -> None:
    """[RPCPH-FR-01] A malformed `Allowed files:` bullet is a named FAIL, not a silent truncation."""
    allowed = "- `tool.py`\n- `src/app.py` (new): trailing prose\n- `README.md`"
    done = _design(repo, _task(repo, "1_fra", allowed=allowed))

    assert done.returncode == 1, _output(done)
    assert "unparseable Allowed files bullet" in done.stdout
    assert "- `src/app.py` (new): trailing prose" in done.stdout


def test_rpcph_fr_01_rejects_bdd_traceability_tests_without_required_flags(
    repo: Path,
) -> None:
    """[RPCPH-FR-01] `check_bdd_traceability.py tests` needs both `--scenarios` and `--roots`."""
    rows = (
        RED
        + GREEN
        + TIER_B
        + (f"| V5 | TIER-C | `python3 {KIT_BDD_SCRIPT} tests` | exit 0 | — |\n")
    )
    done = _design(repo, _task(repo, "1_frb", rows=rows))

    assert done.returncode == 1, _output(done)
    assert "check_bdd_traceability.py tests requires both --scenarios" in done.stdout
    assert "--roots" in done.stdout


def test_rpcph_fr_01_rejects_invented_kit_flag_in_decisions(repo: Path) -> None:
    """[RPCPH-FR-01] An option the kit script does not define is reported with the script name."""
    decisions = "- Acknowledge with `sync_contracts.py ack --notes 'hello'`.\n"
    done = _design(repo, _task(repo, "1_frc", decisions=decisions))

    assert done.returncode == 1, _output(done)
    assert "sync_contracts.py" in done.stdout
    assert "--notes" in done.stdout


def _command_paths(command: str) -> list[str]:
    return ctc.command_paths(command)[0]


def test_rpcph_ec_01_inline_code_is_dropped_only_before_the_script_filename() -> None:
    """`-c`/`-e` payloads are program text only in the interpreter-option prefix; script arguments keep their paths."""
    for command in (
        "python3 scripts/runner.py -c configs/later.yaml",
        "env A=1 python3 scripts/runner.py -e configs/later.yaml",
        "uv run python3 scripts/runner.py --mode x -c configs/later.yaml",
        "python3 -m pytest -c configs/later.yaml",
    ):
        assert "configs/later.yaml" in _command_paths(command), command

    assert "a/b/c" not in _command_paths("python3 -c \"print('a/b/c')\"")
    assert "a/b/c" not in _command_paths("env A=1 python3 -c \"print('a/b/c')\"")
    after = _command_paths("python3 -c \"print('a/b/c')\" tests/after.py")
    assert "a/b/c" not in after and "tests/after.py" in after


def test_rpcph_ec_01_script_argument_after_dash_c_is_still_grounded(
    repo: Path,
) -> None:
    """A `-c <path>` that follows the script filename is a real path argument, so a missing file fails grounding."""
    rows = (
        RED
        + "| V2 | GREEN | `python3 tool.py -c configs/missing.yaml` | exit 0 | — |\n"
        + TIER_B
        + TIER_C
    )
    done = _design(repo, _task(repo, "1_dc", rows=rows))

    assert done.returncode == 1, _output(done)
    assert "configs/missing.yaml does not exist" in done.stdout


ARITY_SCRIPT = """\
import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--root", "-r")
parser.add_argument("--verbose", action="store_true")
parser.add_argument("--level", action="count")
parser.add_argument("--pair", nargs=2)
parser.add_argument("--maybe", nargs="?")
parser.add_argument("--cache", action=argparse.BooleanOptionalAction)
subs = parser.add_subparsers(dest="cmd")
run = subs.add_parser("run")
run.add_argument("--fast", action="store_true")
subs.add_parser("status").add_argument("--json", action="store_true")
parser.parse_args()
"""


def test_rpcph_st_01_option_values_are_consumed_before_subcommands(
    tmp_path: Path,
) -> None:
    """A value-taking option swallows the next token, so a subcommand name given as its value is not entered."""
    model = ctc._argparse_model(str(_write(tmp_path, "cli.py", ARITY_SCRIPT)))
    assert model is not None
    unknown = ctc._unknown_options

    assert unknown(model, ["--root", "run", "status", "--json"]) == []
    assert unknown(model, ["-r", "run", "status", "--json"]) == []
    assert unknown(model, ["--root=run", "status", "--json"]) == []
    assert unknown(model, ["--pair", "run", "status", "status", "--json"]) == []
    assert unknown(model, ["--root", "run", "run", "--json"]) == [("--json", "run")]


def test_rpcph_st_01_flag_options_do_not_swallow_the_subcommand(
    tmp_path: Path,
) -> None:
    """`store_true`, `count` and `BooleanOptionalAction` options take no value, so the next token still selects the subcommand."""
    model = ctc._argparse_model(str(_write(tmp_path, "cli.py", ARITY_SCRIPT)))
    assert model is not None
    unknown = ctc._unknown_options

    for flag in ("--verbose", "--level", "--cache", "--no-cache", "--maybe"):
        assert unknown(model, [flag, "run", "--nope"]) == [("--nope", "run")], flag
        assert unknown(model, [flag, "status", "--json"]) == [], flag


def test_rpcph_st_01_project_root_value_is_not_the_dispatch_subcommand(
    repo: Path,
) -> None:
    """`dev_config.py --project-root dispatch status --json` enters `status`, as argparse does."""
    decisions = (
        "- Status: `python3 $D3NEXUS_KIT/scripts/dev_config.py --project-root dispatch status --json`.\n"
        "- Bound: `python3 $D3NEXUS_KIT/scripts/dev_config.py --project-root=dispatch status --json`.\n"
    )
    done = _design(repo, _task(repo, "1_pr", decisions=decisions))

    assert done.returncode == 0, _output(done)
    assert "does not define option" not in _output(done)

    wrong = "- Status: `python3 $D3NEXUS_KIT/scripts/dev_config.py --project-root /tmp dispatch status --json`.\n"
    rejected = _design(repo, _task(repo, "2_pr", decisions=wrong))
    assert rejected.returncode == 1, _output(rejected)
    assert "--json" in rejected.stdout


ARITY_WITH_LIMIT_SCRIPT = """\
import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--root", "-r")
parser.add_argument("--limit", type=int)
parser.add_argument("--pair", nargs=2)
subs = parser.add_subparsers(dest="cmd")
subs.add_parser("run").add_argument("--fast", action="store_true")
subs.add_parser("status").add_argument("--json", action="store_true")
parser.parse_args()
"""


def test_option_value_consumption_does_not_swallow_option_tokens(
    tmp_path: Path,
) -> None:
    """Missing option arguments do not hide a following flag; negative numbers and '-' still count as values."""
    model = ctc._argparse_model(
        str(_write(tmp_path, "cli_limit.py", ARITY_WITH_LIMIT_SCRIPT))
    )
    assert model is not None
    unknown = ctc._unknown_options

    assert unknown(model, ["--root", "--invented", "status", "--json"]) == [
        ("--invented", "")
    ]
    assert unknown(model, ["-r", "--invented", "status", "--json"]) == [
        ("--invented", "")
    ]
    assert unknown(model, ["--pair", "one", "--invented", "status", "--json"]) == [
        ("--invented", "")
    ]
    assert unknown(model, ["--limit", "-1", "status", "--json"]) == []
    assert unknown(model, ["--limit", "-0.5e2", "status", "--json"]) == []
    assert unknown(model, ["--root", "-", "status", "--json"]) == []
    assert unknown(model, ["--root", "--", "--not-an-option"]) == []


def test_dev_config_project_root_without_value_reports_following_unknown_flag(
    repo: Path,
) -> None:
    """`dev_config.py --project-root --invented status --json` fails naming `--invented`."""
    decisions = "- Bad: `python3 $D3NEXUS_KIT/scripts/dev_config.py --project-root --invented status --json`.\n"
    done = _design(repo, _task(repo, "1_r2_opt", decisions=decisions))

    assert done.returncode == 1, _output(done)
    assert "--invented" in done.stdout


def test_interpreter_option_operands_do_not_end_inline_code_filtering() -> None:
    """Value-taking interpreter flags are consumed inside the prefix before `-c`/`-e` inline code."""
    for command in (
        "python3 -W ignore -c \"print('a/b/c')\"",
        "python3 -X dev -c \"print('a/b/c')\"",
        "python3 -Q new -c \"print('a/b/c')\"",
        "python3 -Wignore -Xdev -uc \"print('a/b/c')\"",
        'bash -o pipefail -c "echo a/b/c"',
        'bash +o errexit -e -c "echo a/b/c"',
        'bash -euo pipefail -c "echo a/b/c"',
        'bash -eoc pipefail "echo a/b/c"',
        "deno -c deno.json eval \"console.log('a/b/c')\"",
    ):
        assert "a/b/c" not in _command_paths(command), command

    node_paths = _command_paths("node -r ./hooks/setup.mjs -e \"console.log('a/b/c')\"")
    assert "hooks/setup.mjs" in node_paths
    assert "a/b/c" not in node_paths

    py_script_paths = _command_paths(
        "python3 -W ignore scripts/runner.py -c configs/later.yaml"
    )
    assert "scripts/runner.py" in py_script_paths
    assert "configs/later.yaml" in py_script_paths

    sh_script_paths = _command_paths("bash -e scripts/missing.sh")
    assert "scripts/missing.sh" in sh_script_paths


def test_interpreter_value_options_grounding_and_kit_cli_validation(
    repo: Path,
) -> None:
    """`-W`/`-X`/`-o` inline snippets pass grounding, while `-W ignore <kit_script.py>` still validates CLI flags."""
    rows = (
        RED
        + "| V2 | GREEN | `python3 -W ignore -c \"print('a/b/c')\" && python3 -X dev -c \"print('d/e/f')\"` | exit 0 | — |\n"
        + TIER_B
        + TIER_C
        + '| V6 | REGRESSION | `bash -o pipefail -c "echo g/h/i" && bash +o errexit -e -c "echo j/k/l"` | exit 0 | — |\n'
    )
    inline_only = '- Inline: `python3 -c "dev_config.py" --invented`.\n'
    ok_done = _design(
        repo, _task(repo, "1_r2_interp_ok", rows=rows, decisions=inline_only)
    )
    assert ok_done.returncode == 0, _output(ok_done)

    bad_kit = "- Flagged: `python3 -W ignore $D3NEXUS_KIT/scripts/dev_config.py --invented`.\n"
    bad_done = _design(repo, _task(repo, "2_r2_interp_bad", decisions=bad_kit))
    assert bad_done.returncode == 1, _output(bad_done)
    assert "--invented" in bad_done.stdout

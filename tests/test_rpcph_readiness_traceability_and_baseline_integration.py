"""Tier C integration tests for Task 04: readiness tracked links, baseline parity, traceability, wave order.

Covers: RPCPH-HP-04, RPCPH-EC-04, RPCPH-ST-04, RPCPH-AR-04, RPCPH-FR-04
"""

from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
import sys
from collections.abc import Callable

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
READINESS = IMPL_SCRIPTS / "check_epic_readiness.py"

if str(IMPL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(IMPL_SCRIPTS))

import check_epic_readiness as cer  # noqa: E402
from test_check_epic_readiness import build_ready_epic  # noqa: E402

EPIC = "demo_epic"
# Variables a worker environment fills in; the host values must not leak into the assertions.
WORKER_ENV_KEYS = (
    "CARGO_BUILD_JOBS",
    "RUST_TEST_THREADS",
    "NEXTEST_TEST_THREADS",
    "D3NEXUS_RUST_JOB_LIMITS",
    "PAGER",
    "GIT_PAGER",
    "D3NEXUS_PAGER_GUARD",
)
ENV_PROBE_COMMAND = (
    'python3 -c \'import os, pathlib; p = pathlib.Path("build"); '
    'p.mkdir(exist_ok=True); (p / "worker_env.txt").write_text('
    '"jobs=%s pager=%s" % (os.environ.get("CARGO_BUILD_JOBS", ""), '
    'os.environ.get("PAGER", "")))\''
)


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)


def _commit_all(root: Path) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "snapshot")


def _epic_file(root: Path, name: str) -> Path:
    return root / ".devtool" / "epic" / EPIC / name


def _rewrite(path: Path, update: Callable[[str], str]) -> None:
    path.write_text(update(path.read_text(encoding="utf-8")), encoding="utf-8")


def _update_task(root: Path, name: str, update: Callable[[str], str]) -> None:
    """Rewrite one task in the epic directory and keep its `.devtool/features/` mirror equal."""
    _rewrite(_epic_file(root, name), update)
    mirror = root / ".devtool" / "features" / name
    mirror.write_text(
        _epic_file(root, name)
        .read_text(encoding="utf-8")
        .replace("](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"),
        encoding="utf-8",
    )


def _write_integration_tests(root: Path, *names: str) -> None:
    """Track test files under `tests/integration/` so the design check finds the declared root."""
    for name in names:
        path = root / "tests" / "integration" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_ok() -> None: ...\n", encoding="utf-8")
    _git(root, "add", "tests/integration")


def _readiness(
    root: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(READINESS), EPIC, *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def _lines(done: subprocess.CompletedProcess[str], prefix: str) -> list[str]:
    return [line for line in done.stdout.splitlines() if line.startswith(prefix)]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "demo@example.com")
    _git(root, "config", "user.name", "Demo")
    build_ready_epic(root)
    return root


def test_rpcph_hp_04_backtick_roots_and_baseline_worker_env(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[RPCPH-HP-04] Backticked roots parse cleanly and --baseline runs under the worker env with only .devtool/ dirty."""
    _rewrite(
        _epic_file(repo, "demo_epic.en.md"),
        lambda text: text.replace(
            "Integration test roots: tests/",
            "Integration test roots: `tests/integration/`",
        ),
    )
    _write_integration_tests(repo, "test_demo.py")
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace("`python3 tool.py green`", f"`{ENV_PROBE_COMMAND}`"),
    )
    _commit_all(repo)
    _epic_file(repo, "notes.md").write_text("scratch\n", encoding="utf-8")

    for key in WORKER_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    done = _readiness(repo, "--baseline")

    assert cer.load_context(repo, EPIC).roots == ["tests/integration/"]
    assert done.returncode == 0, done.stdout + done.stderr
    assert "R6 PASS" in done.stdout
    assert "dirty tree" not in done.stdout
    assert "R8 PASS" in done.stdout
    probe = (repo / "build" / "worker_env.txt").read_text(encoding="utf-8")
    assert re.fullmatch(r"jobs=\d+ pager=cat", probe), probe


def test_rpcph_ec_04_baseline_skips_new_globs_and_dirty_trees(repo: Path) -> None:
    """[RPCPH-EC-04] A (new) glob target is skipped quietly, and a dirty non-.devtool file still skips the baseline."""
    (repo / "src").mkdir()
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `src/new_mod/**` (new)",
        ).replace(
            "| V5 | TIER-C |",
            "| V6 | TIER-B | `python3 src/new_mod/a.py` | exit 0 | — |\n| V5 | TIER-C |",
        ),
    )
    _commit_all(repo)

    clean = _readiness(repo, "--baseline")
    assert clean.returncode == 0, clean.stdout + clean.stderr
    assert "R8 PASS" in clean.stdout
    assert not _lines(clean, "R8 WARN"), clean.stdout

    (repo / "README.md").write_text("# Dirty\n", encoding="utf-8")
    dirty = _readiness(repo, "--baseline")
    assert "R8 WARN baseline skipped: dirty tree" in dirty.stdout, dirty.stdout


def test_rpcph_st_04_untraced_clauses_wave_inversion_and_quiet_script(
    repo: Path,
) -> None:
    """[RPCPH-ST-04] An unmapped HLD requirement, a wave-order inversion and a quiet-script stdout mismatch are reported."""
    _rewrite(
        _epic_file(repo, "2026-10-22-demo-epic-design.en.md"),
        lambda text: (
            text
            + "\n- **AC-01**: The first criterion.\n- **AC-02**: The second criterion.\n"
        ),
    )
    _rewrite(
        _epic_file(repo, "demo_epic.en.md"),
        lambda text: text.replace(
            "- [Verification Environment](#verification-environment)\n",
            "- [Spec Requirements](#spec-requirements)\n"
            "- [Verification Environment](#verification-environment)\n",
            1,
        ).replace(
            "## Verification Environment\n",
            "## Spec Requirements\n\n"
            "| Requirement | Scenario / Task |\n|---|---|\n"
            "| AC-01 | DEMO-HP-01 |\n| AC-02 |  |\n\n"
            "## Verification Environment\n",
            1,
        ),
    )
    _update_task(
        repo,
        "task_1.md",
        lambda text: (
            text.replace(
                "Requirement text for task 1.",
                "Requirement text for task 1 covering AC-01. "
                "`scripts/quiet_tool.py` prints nothing on success.",
            )
            .replace(
                "Allowed files:\n- `tool.py`",
                "Allowed files:\n- `tool.py`\n- `scripts/quiet_tool.py` (new)",
            )
            .replace("`python3 tool.py green`", "`python3 scripts/later_cli.py`")
        ),
    )
    _update_task(
        repo,
        "task_2.md",
        lambda text: text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `scripts/later_cli.py` (new)",
        ).replace(
            "| V2 | GREEN | `python3 tool.py green2` | exit 0 | — |",
            '| V2 | GREEN | `python3 scripts/quiet_tool.py` | exit 0; contains "snapshot" | — |',
        ),
    )

    done = _readiness(repo)

    assert done.returncode == 1, done.stdout + done.stderr
    fails = _lines(done, "R6 FAIL")
    assert any("AC-02" in line for line in fails), done.stdout
    assert not any("AC-01" in line for line in fails), done.stdout
    assert any(
        "task_1.md:V2" in line and "scripts/later_cli.py" in line for line in fails
    ), done.stdout
    assert not any("quiet_tool.py" in line for line in fails), done.stdout
    warns = _lines(done, "R6 WARN")
    assert any(
        "task_2.md:V2" in line
        and "task_1.md" in line
        and "snapshot" in line
        and "scripts/quiet_tool.py" in line
        for line in warns
    ), done.stdout


def test_rpcph_st_04_covered_scenario_names_later_wave_path_and_symbol(
    repo: Path,
) -> None:
    """[RPCPH-ST-04] A covered scenario that names a later task's (new) path fails and one that names its new symbol warns."""
    step = "  Given something\n  When something happens\n"
    scenario = (
        '  Given "scripts/later_cli.py" and the later_helper function\n'
        "  When something happens\n"
    )
    _rewrite(
        _epic_file(repo, "bdd_scenarios.en.md"),
        lambda text: text.replace(step, scenario),
    )
    _update_task(repo, "task_1.md", lambda text: text.replace(step, scenario))
    _update_task(
        repo,
        "task_2.md",
        lambda text: text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `scripts/later_cli.py` (new)",
        ).replace(
            "  - `tool.py`: `run`",
            "  - `tool.py`: `run`, new `later_helper`",
        ),
    )

    done = _readiness(repo)

    assert done.returncode == 1, done.stdout + done.stderr
    assert any(
        "task_1.md: covered scenario" in line and "scripts/later_cli.py" in line
        for line in _lines(done, "R6 FAIL")
    ), done.stdout
    assert any(
        "task_1.md" in line and "later_helper" in line and "task_2.md" in line
        for line in _lines(done, "R6 WARN")
    ), done.stdout


def test_rpcph_ar_04_shared_roots_parser_and_tracked_links_in_r1(repo: Path) -> None:
    """[RPCPH-AR-04] No local roots parser remains and R1 rejects a link to an untracked local file."""
    tree = ast.parse(READINESS.read_text(encoding="utf-8"))
    defined = {
        node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
    }
    assert "parse_integration_test_roots" not in defined

    _commit_all(repo)
    (repo / "data").mkdir()
    (repo / "data" / "untracked.csv").write_text("a,b\n", encoding="utf-8")
    _rewrite(
        _epic_file(repo, "2026-10-22-demo-epic-design.en.md"),
        lambda text: text + "\nSee [the data](../../../data/untracked.csv).\n",
    )
    rejected = _readiness(repo)
    assert rejected.returncode == 1, rejected.stdout + rejected.stderr
    r1 = _lines(rejected, "R1 FAIL")
    assert any("check_document.py" in line and "untracked" in line for line in r1), (
        rejected.stdout
    )

    _git(repo, "add", "data/untracked.csv")
    accepted = _readiness(repo)
    assert not _lines(accepted, "R1 FAIL"), accepted.stdout


def test_rpcph_fr_04_backticked_root_does_not_hide_uncovered_tier_c_file(
    repo: Path,
) -> None:
    """[RPCPH-FR-04] A backticked Integration test roots entry no longer hides an uncovered TIER-C test file."""
    _rewrite(
        _epic_file(repo, "demo_epic.en.md"),
        lambda text: text.replace(
            "Integration test roots: tests/",
            "Integration test roots: `tests/integration/`",
        ).replace(
            "Integration results: python3 tool.py int -> build/test-results/int.xml",
            "Integration results: pytest tests/integration/test_covered.py -> build/out.xml",
        ),
    )
    _write_integration_tests(repo, "test_covered.py", "test_missing.py")
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace(
            "`python3 tool.py int` | exit 0; results build/test-results/int.xml",
            "`pytest tests/integration/test_missing.py` | exit 0; results build/out.xml",
        ),
    )

    done = _readiness(repo)

    assert done.returncode == 1, done.stdout + done.stderr
    assert any(
        "tests/integration/test_missing.py is in no Integration results command" in line
        for line in _lines(done, "R6 FAIL")
    ), done.stdout


def test_rpcph_st_04_wave_inversion_sees_paths_after_the_script_filename(
    repo: Path,
) -> None:
    """A `-c <path>` after the script filename is a real argument, so a later wave's `(new)` file is still an inversion."""
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace(
            "`python3 tool.py green`", "`python3 tool.py -c configs/later.yaml`"
        ),
    )
    _update_task(
        repo,
        "task_2.md",
        lambda text: text.replace(
            "Allowed files:\n- `tool.py`",
            "Allowed files:\n- `tool.py`\n- `configs/later.yaml` (new)",
        ),
    )

    done = _readiness(repo)

    assert done.returncode == 1, done.stdout + done.stderr
    assert any(
        "task_1.md:V2" in line and "configs/later.yaml" in line
        for line in _lines(done, "R6 FAIL")
    ), done.stdout


SPEC_ROWS = (
    "| AC-01 | DEMO-HP-01 | |\n"
    "| AC-02 | | task_1 |\n"
    "| AC-03 | | |\n"
    "| AC-04 | — | - |\n"
    "| AC-05 | `DEMO-HP-01` | task_1 |\n"
)


@pytest.mark.parametrize(
    "header",
    ["Requirement | Scenario | Task", "Requirement | Task | Scenario"],
)
def test_rpcph_st_04_spec_requirement_mapped_in_any_scenario_or_task_column(
    header: str,
) -> None:
    """A requirement row is mapped once any scenario/task column is populated, whichever order they come in."""
    hld = f"## Spec Requirements\n\n| {header} |\n|---|---|---|\n{SPEC_ROWS}\n## Next\n\nx\n"

    assert cer._unmapped_spec_requirements(hld) == ["AC-03", "AC-04"]


def test_rpcph_st_04_spec_requirement_with_one_mapping_column_is_unchanged() -> None:
    """The single `Scenario / Task` column, and a header naming neither, keep judging the last column."""
    single = "## Spec Requirements\n\n| Requirement | Scenario / Task |\n|---|---|\n| AC-01 | X-01 |\n| AC-02 |  |\n\n## Next\n\nx\n"
    assert cer._unmapped_spec_requirements(single) == ["AC-02"]

    plain = "## Spec Requirements\n\n| Requirement | Covered by |\n|---|---|\n| AC-01 | X-01 |\n| AC-02 | |\n\n## Next\n\nx\n"
    assert cer._unmapped_spec_requirements(plain) == ["AC-02"]


def test_rpcph_st_04_readiness_accepts_a_scenario_only_requirement_row(
    repo: Path,
) -> None:
    """`Requirement | Scenario | Task` with `AC-01 | DEMO-HP-01 |` passes R6, and a row mapped nowhere still fails."""
    _rewrite(
        _epic_file(repo, "2026-10-22-demo-epic-design.en.md"),
        lambda text: (
            text
            + "\n- **AC-01**: The first criterion.\n- **AC-02**: The second criterion.\n"
        ),
    )
    _rewrite(
        _epic_file(repo, "demo_epic.en.md"),
        lambda text: text.replace(
            "- [Verification Environment](#verification-environment)\n",
            "- [Spec Requirements](#spec-requirements)\n"
            "- [Verification Environment](#verification-environment)\n",
            1,
        ).replace(
            "## Verification Environment\n",
            "## Spec Requirements\n\n"
            "| Requirement | Scenario | Task |\n|---|---|---|\n"
            "| AC-01 | DEMO-HP-01 | |\n| AC-02 | | |\n\n"
            "## Verification Environment\n",
            1,
        ),
    )
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace(
            "Requirement text for task 1.",
            "Requirement text for task 1 covering AC-01 and AC-02.",
        ),
    )

    done = _readiness(repo)

    fails = _lines(done, "R6 FAIL")
    assert any("AC-02" in line for line in fails), done.stdout
    assert not any("AC-01" in line for line in fails), done.stdout

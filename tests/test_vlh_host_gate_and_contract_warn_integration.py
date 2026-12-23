"""Unit and integration tests for Task 06: per-signal hermetic host-gate defaults,
heavy-slot subprocess isolation/reaping, verify.sh FAIL-line extraction, and
design-time full scripts/verify.sh warnings in check_task_contract.py / check_epic_readiness.py.

Covers BDD scenarios:
- VLH-HP-05: resolve_host_load_gate evaluates VERIFY_SH_ACTIVE=1 and PYTEST_CURRENT_TEST exemptions independently per signal
- VLH-EC-04: check_task_contract.py --design and check_epic_readiness.py warn on RED, GREEN, and REGRESSION rows invoking full scripts/verify.sh
- VLH-EC-05: check_task_contract.py --design emits zero verify.sh warnings for --static-only, VERIFY_SH_ACTIVE=1, TIER-B rows, or read-only text assertions
- VLH-ST-02: Heavy-slot queuing tests in test_gfhs_fast_path_and_runner.py pass under ambient D3NEXUS_HOST_LOAD_MAX and D3NEXUS_HOST_MEMORY_GATE pressure
- VLH-FR-03: _assert_verify_sh_passes surfaces FAIL suite lines ahead of truncated stdout tails and slot helpers reap child processes on error
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

import dtrp_support

REPO_ROOT = Path(__file__).resolve().parent.parent
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
HOST_SEMAPHORE_PATH = QC_SCRIPTS / "_host_heavy_semaphore.py"
CONTRACT_SCRIPT = DEV_IMPL_SCRIPTS / "check_task_contract.py"
GFHS_TEST_PATH = REPO_ROOT / "tests" / "test_gfhs_fast_path_and_runner.py"
OHK_TEST_PATH = REPO_ROOT / "tests" / "test_ohk_docs_and_acceptance.py"
SPEED_GUIDE_PATH = (
    REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if (
        existing is not None
        and Path(str(existing.__file__)).resolve() == path.resolve()
    ):
        return existing
    parent = str(path.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _task_with_rows(
    stem: str,
    *,
    rows_md: str,
    dod_refs: str,
    allowed: tuple[str, ...] | None = None,
    blocked_by: tuple[str, ...] = (),
    mention: str = "",
) -> str:
    """Build a valid dtrp_support task file replacing the Verification table and DoD refs."""
    text = dtrp_support.task_text(
        stem,
        allowed=allowed,
        blocked_by=blocked_by,
        mention=mention,
    )
    old_block_start = text.index("| V1 | RED |")
    old_block_end = text.index("\n\n## Stop and Report If")
    text = text[:old_block_start] + rows_md + text[old_block_end:]
    text = text.replace(
        "- [ ] All checks pass (V2, V3, V4, V5).",
        f"- [ ] All checks pass ({dod_refs}).",
    )
    return text


def _run_contract_design(
    repo: Path,
    *extra_args: str,
) -> subprocess.CompletedProcess[str]:
    home = repo.parent / "home"
    home.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "REAL_HOME": str(home),
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    epic_dir = repo / dtrp_support.EPIC_PATH
    task_paths = sorted(str(epic_dir / f"{stem}.md") for stem in dtrp_support.STEMS)
    cmd = [
        sys.executable,
        str(CONTRACT_SCRIPT),
        "--design",
        *extra_args,
        "--hld",
        str(epic_dir / f"{dtrp_support.EPIC}.md"),
        "--tasks",
        *task_paths,
    ]
    return subprocess.run(
        cmd,
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_vlh_hp_05_resolve_host_load_gate_evaluates_per_signal_hermetic_exemption() -> (
    None
):
    """[VLH-HP-05] [Tier A - Unit] resolve_host_load_gate evaluates VERIFY_SH_ACTIVE=1
    and PYTEST_CURRENT_TEST exemptions independently per signal.
    """
    sem = _load_module("_host_heavy_semaphore", HOST_SEMAPHORE_PATH)

    markers = (
        {"VERIFY_SH_ACTIVE": "1"},
        {"PYTEST_CURRENT_TEST": "tests/test_x.py::test_y (call)"},
    )
    for marker in markers:
        # Hermetic marker alone disables both signals.
        assert sem.resolve_host_load_gate(dict(marker)) is None

        # Explicit memory gate must NOT re-enable CPU load throttling.
        mem_gate = sem.resolve_host_load_gate(
            {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"}
        )
        assert mem_gate is not None
        assert mem_gate.max_load_ratio == 0.0
        assert mem_gate.memory_level == 4

        # Explicit load max must NOT re-enable memory pressure throttling.
        load_gate = sem.resolve_host_load_gate(
            {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"}
        )
        assert load_gate is not None
        assert load_gate.max_load_ratio == 1.25
        assert load_gate.memory_level == 0

        # Both explicitly set activates both signals with their requested values.
        both_gate = sem.resolve_host_load_gate(
            {
                **marker,
                "D3NEXUS_HOST_LOAD_MAX": "1.5",
                "D3NEXUS_HOST_MEMORY_GATE": "2",
                "D3NEXUS_HOST_LOAD_WAIT": "45",
            }
        )
        assert both_gate is not None
        assert both_gate.max_load_ratio == 1.5
        assert both_gate.memory_level == 2
        assert both_gate.wait_seconds == 45.0

        # Invalid or zero explicit values fall back to hermetic off (0.0 / 0) -> None.
        assert (
            sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_MEMORY_GATE": "0"})
            is None
        )
        assert (
            sem.resolve_host_load_gate(
                {**marker, "D3NEXUS_HOST_MEMORY_GATE": "invalid"}
            )
            is None
        )
        assert (
            sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_LOAD_MAX": "0"}) is None
        )
        assert (
            sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_LOAD_MAX": "-2"})
            is None
        )
        assert (
            sem.resolve_host_load_gate({**marker, "D3NEXUS_HOST_LOAD_MAX": "bad"})
            is None
        )

    # Non-hermetic environment keeps standard defaults.
    normal_gate = sem.resolve_host_load_gate({})
    assert normal_gate is not None
    assert normal_gate.max_load_ratio == sem.DEFAULT_HOST_LOAD_MAX
    assert normal_gate.memory_level == sem.DEFAULT_HOST_MEMORY_LEVEL

    # Held heavy slot always bypasses the gate regardless of explicit overrides.
    assert (
        sem.resolve_host_load_gate(
            {
                "D3NEXUS_HEAVY_SLOT_HELD_DIR": "/tmp/held",
                "D3NEXUS_HOST_LOAD_MAX": "1.25",
                "D3NEXUS_HOST_MEMORY_GATE": "4",
            }
        )
        is None
    )


def test_vlh_ec_04_design_contract_and_readiness_warn_on_full_verify_sh_rows(
    tmp_path: Path,
) -> None:
    """[VLH-EC-04] [Tier C - Integration] check_task_contract.py --design and
    check_epic_readiness.py warn on RED, GREEN, and REGRESSION rows invoking full scripts/verify.sh.
    """
    spawn_test_src = (
        "import subprocess\n\n"
        "def test_spawns_full_verify():\n"
        '    proc = subprocess.run(["bash", "scripts/verify.sh", "--full"], check=False)\n'
        "    assert proc.returncode == 0\n"
    )
    alpha = _task_with_rows(
        "task_01_alpha",
        rows_md=(
            "| V1 | RED | `python3 tool.py red1` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green1` | exit 0 | — |\n"
            "| V3 | REGRESSION | `bash scripts/verify.sh --quiet` | exit 0 | — |\n"
            "| V4 | TIER-B | `ruff check src/calc.py tests/test_task_01_alpha.py` | exit 0 | — |\n"
            "| V5 | TIER-B | `mypy src/calc.py tests/test_task_01_alpha.py` | exit 0 | — |\n"
            "| V6 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5, V6",
        allowed=("src/calc.py", "tests/test_task_01_alpha.py (new)"),
        mention="Carries LCD-1.",
    )
    beta = _task_with_rows(
        "task_02_beta",
        rows_md=(
            "| V1 | RED | `python3 tool.py red2` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green2` | exit 0 | — |\n"
            "| V3 | REGRESSION | `python3 -m pytest -q tests/test_full_verify_spawn.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `ruff check src/fmt.py tests/test_task_02_beta.py` | exit 0 | — |\n"
            "| V5 | TIER-B | `mypy src/fmt.py tests/test_task_02_beta.py` | exit 0 | — |\n"
            "| V6 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5, V6",
        allowed=("src/fmt.py", "tests/test_task_02_beta.py (new)"),
        blocked_by=("task_01_alpha",),
        mention="Carries LCD-2.",
    )
    gamma = dtrp_support.task_text("task_03_gamma", blocked_by=("task_02_beta",))

    repo = dtrp_support.make_design_repo(
        tmp_path,
        tasks={
            "task_01_alpha": alpha,
            "task_02_beta": beta,
            "task_03_gamma": gamma,
        },
        base_files={"tests/test_full_verify_spawn.py": spawn_test_src},
    )

    contract_res = _run_contract_design(repo)
    assert contract_res.returncode == 0, contract_res.stdout + contract_res.stderr
    assert "task_01_alpha:V3" in contract_res.stderr
    assert "task_02_beta:V3" in contract_res.stderr
    assert "scripts/verify.sh" in contract_res.stderr
    warn_lines = [
        ln.strip()
        for ln in contract_res.stderr.splitlines()
        if ln.strip().startswith("warning: ") and "scripts/verify.sh" in ln
    ]
    assert len(warn_lines) == 2

    readiness_res = dtrp_support.readiness(repo)
    assert readiness_res.returncode == 0, readiness_res.stdout + readiness_res.stderr
    out_lines = readiness_res.stdout.splitlines()
    r1_warns = [
        ln
        for ln in out_lines
        if ln.startswith("R1 WARN check_task_contract.py --design: warning:")
        and "scripts/verify.sh" in ln
    ]
    assert len(r1_warns) == 2, readiness_res.stdout
    assert any("task_01_alpha:V3" in ln for ln in r1_warns)
    assert any("task_02_beta:V3" in ln for ln in r1_warns)
    # task_03_gamma is a default fixture task: it adds its own RED-row warning.
    assert out_lines[-1] == "Result: 0 FAIL, 3 WARN — PASS"


def test_vlh_ec_04_readiness_propagates_verify_sh_warnings_even_when_contract_fails(
    tmp_path: Path,
) -> None:
    """check_epic_readiness.py surfaces R1 WARN lines from check_task_contract.py --design
    regardless of whether check_task_contract.py exits 0 or non-zero.
    """
    alpha = _task_with_rows(
        "task_01_alpha",
        rows_md=(
            "| V1 | RED | `bash scripts/verify.sh --quiet` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green1` | exit 0 | — |\n"
            "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `mypy tool.py` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5",
        allowed=("src/calc.py", "tests/test_task_01_alpha.py (new)"),
        mention="Carries LCD-1.",
    )
    # Introduce a deliberate contract problem (untracked non-new file in Allowed files)
    alpha = alpha.replace(
        "- `src/calc.py`",
        "- `src/calc.py`\n- `src/does_not_exist.py`",
        1,
    )
    tasks = dtrp_support.default_tasks()
    tasks["task_01_alpha"] = alpha
    repo = dtrp_support.make_design_repo(tmp_path, tasks=tasks)

    readiness_res = dtrp_support.readiness(repo)
    assert readiness_res.returncode == 1
    out_lines = readiness_res.stdout.splitlines()
    assert any(
        ln.startswith("R1 FAIL check_task_contract.py --design:") for ln in out_lines
    )
    assert any(
        ln.startswith("R1 WARN check_task_contract.py --design: warning:")
        and "task_01_alpha:V1" in ln
        for ln in out_lines
    )


def test_readiness_relays_a_design_warning_that_does_not_mention_verify_sh(
    tmp_path: Path,
) -> None:
    """Obs 2508: a `warning:` line of the design check reaches the readiness output."""
    repo = dtrp_support.make_design_repo(tmp_path)

    contract_res = _run_contract_design(repo)
    assert contract_res.returncode == 0, contract_res.stdout + contract_res.stderr
    warnings = [
        ln.strip()
        for ln in contract_res.stderr.splitlines()
        if ln.strip().startswith("warning: task_03_gamma: RED row has no production")
    ]
    assert len(warnings) == 1, contract_res.stderr
    assert "scripts/verify.sh" not in warnings[0]

    readiness_res = dtrp_support.readiness(repo)

    assert (
        f"R1 WARN check_task_contract.py --design: {warnings[0]}"
        in readiness_res.stdout.splitlines()
    ), readiness_res.stdout


def test_readiness_relays_a_design_warning_the_checker_stores_without_a_prefix(
    tmp_path: Path,
) -> None:
    """Obs 2508: a warning the checker records without `warning: ` is relayed like the others."""
    tasks = dtrp_support.default_tasks()
    tasks["task_01_alpha"] = dtrp_support.task_text(
        "task_01_alpha",
        labels=("architecture",),
        review_tier="skip",
        mention="Carries LCD-1.",
    )
    repo = dtrp_support.make_design_repo(tmp_path, tasks=tasks)

    readiness_res = dtrp_support.readiness(repo)

    assert (
        "R1 WARN check_task_contract.py --design: warning: task_01_alpha:frontmatter: "
        "review_tier 'skip' suppresses routine label review on high-risk labels "
        "['architecture']"
    ) in readiness_res.stdout.splitlines(), readiness_res.stdout + readiness_res.stderr


def test_readiness_does_not_relay_a_warning_about_the_host(tmp_path: Path) -> None:
    """Obs 2508: a missing executable describes the host, so readiness leaves it out."""
    alpha = _task_with_rows(
        "task_01_alpha",
        rows_md=(
            "| V1 | RED | `python3 tool.py red1` | exit 1 | — |\n"
            "| V2 | GREEN | `tool_absent_from_path_2508 green1` | exit 0 | — |\n"
            "| V3 | TIER-B | `ruff check src/calc.py tests/test_task_01_alpha.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `mypy src/calc.py tests/test_task_01_alpha.py` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5",
        allowed=("src/calc.py", "tests/test_task_01_alpha.py (new)"),
        mention="Carries LCD-1.",
    )
    tasks = dtrp_support.default_tasks()
    tasks["task_01_alpha"] = alpha
    repo = dtrp_support.make_design_repo(tmp_path, tasks=tasks)

    contract_res = _run_contract_design(repo)
    assert contract_res.returncode == 0, contract_res.stdout + contract_res.stderr
    assert (
        "warning: task_01_alpha:V2: executable tool_absent_from_path_2508 "
        "not found on PATH"
    ) in contract_res.stderr

    readiness_res = dtrp_support.readiness(repo)

    assert readiness_res.returncode == 0, readiness_res.stdout + readiness_res.stderr
    assert "not found on PATH" not in readiness_res.stdout


def test_vlh_ec_05_design_contract_emits_zero_verify_sh_warnings_on_safe_rows(
    tmp_path: Path,
) -> None:
    """[VLH-EC-05] [Tier C - Integration] check_task_contract.py --design emits zero
    verify.sh warnings for --static-only, VERIFY_SH_ACTIVE=1, TIER-B rows, or read-only text assertions.
    """
    spawn_test_src = (
        "import subprocess\n\n"
        "def test_spawns_full_verify():\n"
        '    subprocess.run(["bash", "scripts/verify.sh", "--full"], check=False)\n'
    )
    reads_text_src = (
        "from pathlib import Path\n\n"
        "def test_reads_verify_text():\n"
        '    assert "VERIFY_SH_ACTIVE" in Path("scripts/verify.sh").read_text()\n'
    )
    minikit_test_src = (
        "import subprocess\n"
        "from pathlib import Path\n\n"
        "def test_minikit_verify(tmp_path: Path):\n"
        "    kit = tmp_path / 'kit'\n"
        '    subprocess.run(["bash", "scripts/verify.sh"], cwd=kit, check=False)\n'
    )
    static_only_spawn_src = (
        "import subprocess\n"
        "from pathlib import Path\n"
        "REPO_ROOT = Path(__file__).resolve().parent.parent\n\n"
        "def test_static_only_verify():\n"
        '    subprocess.run(["bash", "scripts/verify.sh", "--static-only"], cwd=REPO_ROOT, check=False)\n'
    )

    alpha = _task_with_rows(
        "task_01_alpha",
        rows_md=(
            "| V1 | RED | `python3 tool.py red1` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green1` | exit 0 | — |\n"
            "| V3 | REGRESSION | `bash scripts/verify.sh --static-only --quiet` | exit 0 | — |\n"
            "| V4 | TIER-B | `ruff check src/calc.py tests/test_task_01_alpha.py && mypy src/calc.py tests/test_task_01_alpha.py && bash scripts/verify.sh --quiet` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5",
        allowed=("src/calc.py", "tests/test_task_01_alpha.py (new)"),
        mention="Carries LCD-1.",
    )
    beta = _task_with_rows(
        "task_02_beta",
        rows_md=(
            "| V1 | RED | `python3 tool.py red2` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green2` | exit 0 | — |\n"
            "| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q tests/test_full_verify_spawn.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `ruff check src/fmt.py tests/test_task_02_beta.py && mypy src/fmt.py tests/test_task_02_beta.py` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5",
        allowed=("src/fmt.py", "tests/test_task_02_beta.py (new)"),
        blocked_by=("task_01_alpha",),
        mention="Carries LCD-2.",
    )
    gamma = _task_with_rows(
        "task_03_gamma",
        rows_md=(
            "| V1 | RED | `python3 tool.py red3` | exit 1 | — |\n"
            "| V2 | GREEN | `python3 tool.py green3` | exit 0 | — |\n"
            "| V3 | REGRESSION | `python3 -m pytest -q tests/test_reads_verify_text.py tests/test_minikit_verify.py tests/test_static_only_spawn.py` | exit 0 | — |\n"
            "| V4 | TIER-B | `ruff check tests/test_task_03_gamma.py && mypy tests/test_task_03_gamma.py` | exit 0 | — |\n"
            "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |"
        ),
        dod_refs="V2, V3, V4, V5",
        blocked_by=("task_02_beta",),
    )

    repo = dtrp_support.make_design_repo(
        tmp_path,
        tasks={
            "task_01_alpha": alpha,
            "task_02_beta": beta,
            "task_03_gamma": gamma,
        },
        base_files={
            "tests/test_full_verify_spawn.py": spawn_test_src,
            "tests/test_reads_verify_text.py": reads_text_src,
            "tests/test_minikit_verify.py": minikit_test_src,
            "tests/test_static_only_spawn.py": static_only_spawn_src,
        },
    )

    res = _run_contract_design(repo, "--json")
    assert res.returncode == 0, res.stdout + res.stderr
    payload = json.loads(res.stdout)
    assert payload["status"] == "PASS"
    assert not any("scripts/verify.sh" in w for w in payload["warnings"]), payload[
        "warnings"
    ]


def test_check_full_verify_sh_rows_unit_branch_coverage(tmp_path: Path) -> None:
    """Exercise all positive and negative branches of check_full_verify_sh_rows and AST inspection."""
    ctc = _load_module("check_task_contract", CONTRACT_SCRIPT)

    (tmp_path / "tests").mkdir()
    (tmp_path / ".hidden").mkdir()

    # Hidden dot-prefixed directory must remain intact (never stripped via .lstrip("./")).
    hidden_spawn = tmp_path / ".hidden" / "test_dot_spawn.py"
    hidden_spawn.write_text(
        "import subprocess\n"
        "from pathlib import Path\n"
        "KIT_ROOT = Path('.')\n"
        "def test_x():\n"
        '    subprocess.Popen(["bash", "scripts/verify.sh"], cwd=KIT_ROOT)\n',
        encoding="utf-8",
    )
    repo_root_spawn = tmp_path / "tests" / "test_repo_root_spawn.py"
    repo_root_spawn.write_text(
        "import subprocess\n"
        "REPO_ROOT = '.'\n"
        "def test_y():\n"
        '    subprocess.check_call(["sh", "./scripts/verify.sh"], cwd=REPO_ROOT)\n',
        encoding="utf-8",
    )
    syntax_err_file = tmp_path / "tests" / "test_broken_syntax.py"
    syntax_err_file.write_text("def broken(:\n", encoding="utf-8")

    class _FakeRow:
        def __init__(self, row_id: str, phase: str, command: str) -> None:
            self.id = row_id
            self.phase = phase
            self.command = command

    class _FakeChecker:
        def __init__(self, root: Path) -> None:
            self.root = root
            self.warnings: list[str] = []

    checker = _FakeChecker(tmp_path)
    rows = [
        # Direct with repeated ./ prefix and chained duplicate -> warns at most once per row
        _FakeRow(
            "V1",
            "RED",
            "bash ././scripts/verify.sh && bash /opt/kit/scripts/verify.sh",
        ),
        # Direct with env -u FOO VERIFY_SH_ACTIVE=1 -> skipped
        _FakeRow(
            "V2",
            "GREEN",
            "env -u FOO VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --quiet",
        ),
        # Direct with bare VERIFY_SH_ACTIVE=1 -> skipped
        _FakeRow("V3", "REGRESSION", "VERIFY_SH_ACTIVE=1 bash scripts/verify.sh"),
        # Direct where VERIFY_SH_ACTIVE is subsequently unset via env -u -> warns
        _FakeRow(
            "V4",
            "REGRESSION",
            "VERIFY_SH_ACTIVE=1 env -u VERIFY_SH_ACTIVE bash scripts/verify.sh",
        ),
        # Indirect dot-prefixed directory with node_id and leading ./ -> warns with .hidden/test_dot_spawn.py
        _FakeRow(
            "V5",
            "GREEN",
            "python3 -m pytest -q ./.hidden/test_dot_spawn.py::test_x",
        ),
        # Indirect cwd=REPO_ROOT + second spawning file in same row -> warns at most once per row
        _FakeRow(
            "V6",
            "REGRESSION",
            "python3 -m pytest -q tests/test_repo_root_spawn.py .hidden/test_dot_spawn.py",
        ),
        # Broken syntax and missing file -> safely ignored (False)
        _FakeRow(
            "V7",
            "REGRESSION",
            "python3 -m pytest -q tests/test_broken_syntax.py tests/missing.py",
        ),
        # TIER-C row -> ignored
        _FakeRow("V8", "TIER-C", "bash scripts/verify.sh --full"),
    ]

    ctc.check_full_verify_sh_rows(checker, "task_unit", rows)

    assert len(checker.warnings) == 4, checker.warnings
    assert "task_unit:V1: RED row invokes full scripts/verify.sh" in checker.warnings[0]
    assert (
        "task_unit:V4: REGRESSION row invokes full scripts/verify.sh"
        in checker.warnings[1]
    )
    assert (
        "task_unit:V5: GREEN row runs .hidden/test_dot_spawn.py which spawns full scripts/verify.sh"
        in checker.warnings[2]
    )
    assert (
        "task_unit:V6: REGRESSION row runs tests/test_repo_root_spawn.py which spawns full scripts/verify.sh"
        in checker.warnings[3]
    )


@pytest.mark.parametrize(
    ("command", "expected_fragment"),
    [
        pytest.param(
            'bash -c "bash scripts/verify.sh"',
            "invokes full scripts/verify.sh",
            id="bash-c-direct",
        ),
        pytest.param(
            'sh -c "./scripts/verify.sh --quiet"',
            "invokes full scripts/verify.sh",
            id="sh-c-dot-slash",
        ),
        pytest.param(
            'bash -ec "bash scripts/verify.sh"',
            "invokes full scripts/verify.sh",
            id="bash-combined-ec",
        ),
        pytest.param(
            'bash -euo pipefail -c "echo ok && bash scripts/verify.sh"',
            "invokes full scripts/verify.sh",
            id="bash-euo-pipefail-c-chained",
        ),
        pytest.param(
            "env -S 'bash scripts/verify.sh'",
            "invokes full scripts/verify.sh",
            id="env-short-S-direct",
        ),
        pytest.param(
            "env --split-string='bash scripts/verify.sh --quiet'",
            "invokes full scripts/verify.sh",
            id="env-long-split-string-eq",
        ),
        pytest.param(
            "env -S 'bash -c \"bash scripts/verify.sh\"'",
            "invokes full scripts/verify.sh",
            id="env-S-wrapping-bash-c",
        ),
        pytest.param(
            "VERIFY_SH_ACTIVE=1 env -S '-u VERIFY_SH_ACTIVE bash scripts/verify.sh'",
            "invokes full scripts/verify.sh",
            id="env-S-unsets-verify-sh-active",
        ),
        pytest.param(
            'bash -c "python3 -m pytest -q tests/test_repo_root_spawn.py"',
            "runs tests/test_repo_root_spawn.py which spawns full scripts/verify.sh",
            id="bash-c-indirect-pytest",
        ),
        pytest.param(
            'bash -c "bash scripts/verify.sh --static-only"',
            None,
            id="bash-c-static-only-safe",
        ),
        pytest.param(
            'bash -c "VERIFY_SH_ACTIVE=1 ./scripts/verify.sh"',
            None,
            id="bash-c-inner-verify-sh-active-safe",
        ),
        pytest.param(
            'VERIFY_SH_ACTIVE=1 bash -c "bash scripts/verify.sh"',
            None,
            id="bash-c-outer-verify-sh-active-safe",
        ),
        pytest.param(
            "env -S 'VERIFY_SH_ACTIVE=1 bash scripts/verify.sh'",
            None,
            id="env-S-verify-sh-active-safe",
        ),
        pytest.param(
            "env -S 'bash scripts/verify.sh --static-only'",
            None,
            id="env-S-static-only-safe",
        ),
        pytest.param(
            """python3 -c 'print("scripts/verify.sh")'""",
            None,
            id="python-c-not-a-shell-safe",
        ),
    ],
)
def test_check_full_verify_sh_rows_unwraps_shell_c_and_env_s(
    tmp_path: Path, command: str, expected_fragment: str | None
) -> None:
    """check_full_verify_sh_rows unwraps shell -c and env -S wrappers without false positives."""
    ctc = _load_module("check_task_contract", CONTRACT_SCRIPT)

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_repo_root_spawn.py").write_text(
        "import subprocess\n"
        "REPO_ROOT = '.'\n"
        "def test_y():\n"
        '    subprocess.check_call(["sh", "./scripts/verify.sh"], cwd=REPO_ROOT)\n',
        encoding="utf-8",
    )

    class _FakeRow:
        def __init__(self, row_id: str, phase: str, cmd: str) -> None:
            self.id = row_id
            self.phase = phase
            self.command = cmd

    class _FakeChecker:
        def __init__(self, root: Path) -> None:
            self.root = root
            self.warnings: list[str] = []

    checker = _FakeChecker(tmp_path)
    ctc.check_full_verify_sh_rows(
        checker, "task_wrap", [_FakeRow("V1", "REGRESSION", command)]
    )

    if expected_fragment is None:
        assert checker.warnings == [], checker.warnings
    else:
        assert len(checker.warnings) == 1, checker.warnings
        assert expected_fragment in checker.warnings[0], checker.warnings[0]


def test_vlh_st_02_heavy_slot_queuing_passes_under_ambient_host_gate_pressure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """[VLH-ST-02] [Tier C - Integration] Heavy-slot queuing tests in
    test_gfhs_fast_path_and_runner.py pass under ambient D3NEXUS_HOST_LOAD_MAX
    and D3NEXUS_HOST_MEMORY_GATE pressure.
    """
    gfhs = _load_module("test_gfhs_fast_path_and_runner", GFHS_TEST_PATH)

    monkeypatch.setenv("D3NEXUS_HOST_LOAD_MAX", "0.01")
    monkeypatch.setenv("D3NEXUS_HOST_MEMORY_GATE", "2")
    monkeypatch.setenv("D3NEXUS_HOST_LOAD_WAIT", "1")

    st04_dir = tmp_path / "st04"
    st04_dir.mkdir()
    ar02_dir = tmp_path / "ar02"
    ar02_dir.mkdir()

    gfhs._run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat(st04_dir)
    gfhs._run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock(
        ar02_dir
    )


def test_vlh_fr_03_assert_verify_sh_surfaces_fail_lines_and_reaps_children_on_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """[VLH-FR-03] [Tier C - Integration] _assert_verify_sh_passes surfaces FAIL suite
    lines ahead of truncated stdout tails and slot helpers reap child processes on error.
    """
    ohk = _load_module("test_ohk_docs_and_acceptance", OHK_TEST_PATH)
    gfhs = _load_module("test_gfhs_fast_path_and_runner", GFHS_TEST_PATH)

    # Part 1: _assert_verify_sh_passes prepends FAIL lines ahead of 40-line tail.
    fail_line = "  FAIL [§23] tests/test_broken_suite.py (1.20s)"
    trailing = [f"trailing log line {idx}" for idx in range(60)]
    synthetic = subprocess.CompletedProcess(
        args=["bash", "scripts/verify.sh", "--full"],
        returncode=1,
        stdout="\n".join([fail_line, *trailing]),
        stderr="synthetic stderr",
    )
    monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)

    with pytest.raises(AssertionError) as exc_info:
        ohk._assert_verify_sh_passes(synthetic)

    msg = str(exc_info.value)
    assert "FAILING SUITES/SECTIONS:" in msg
    assert "FAIL [§23] tests/test_broken_suite.py" in msg
    assert "trailing log line 20" in msg
    assert msg.index("FAIL [§23] tests/test_broken_suite.py") < msg.index(
        "trailing log line 20"
    )

    # Without any FAIL line, the assertion omits the FAILING SUITES/SECTIONS header.
    no_fail_proc = subprocess.CompletedProcess(
        args=["bash", "scripts/verify.sh", "--full"],
        returncode=1,
        stdout="\n".join(trailing),
        stderr="stderr only",
    )
    with pytest.raises(AssertionError) as no_fail_exc:
        ohk._assert_verify_sh_passes(no_fail_proc)
    assert "FAILING SUITES/SECTIONS:" not in str(no_fail_exc.value)

    # Part 2a: _reap_popen terminates and reaps live child Popen handles on error.
    p1 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    p2 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        try:
            assert p1.poll() is None
            assert p2.poll() is None
            raise RuntimeError("mid-flight peer wait failure")
        except RuntimeError:
            pass
        finally:
            gfhs._reap_popen(p1, p2)

        assert p1.poll() is not None
        assert p2.poll() is not None
    finally:
        for p in (p1, p2):
            if p.poll() is None:
                p.kill()
                p.wait(timeout=2.0)

    # Part 2b: Real ar_02 flow reaps spawned peer Popen handles when communicate() raises mid-flight.
    spawned_handles: list[subprocess.Popen[Any]] = []
    real_popen = subprocess.Popen
    real_communicate = real_popen.communicate
    fail_once = {"triggered": False}

    def _tracking_popen(*args: Any, **kwargs: Any) -> subprocess.Popen[Any]:
        proc = real_popen(*args, **kwargs)
        cmd_arg = args[0] if args else kwargs.get("args", ())
        cmd_tokens = (
            [str(tok) for tok in cmd_arg]
            if isinstance(cmd_arg, (list, tuple))
            else [str(cmd_arg)]
        )
        if any(
            tok.endswith(("verify_polyglot_registry.py", "run_web_peer.py"))
            for tok in cmd_tokens
        ):
            spawned_handles.append(proc)
        return proc

    def _failing_communicate(
        self: subprocess.Popen[Any], *args: Any, **kwargs: Any
    ) -> tuple[Any, Any]:
        if not fail_once["triggered"] and self in spawned_handles:
            fail_once["triggered"] = True
            raise subprocess.TimeoutExpired(cmd=self.args, timeout=0.01)
        return real_communicate(self, *args, **kwargs)

    ar02_reap_dir = tmp_path / "ar02_reap"
    ar02_reap_dir.mkdir()
    try:
        with (
            patch.object(real_popen, "communicate", _failing_communicate),
            patch.object(gfhs.subprocess, "Popen", side_effect=_tracking_popen),
            pytest.raises(subprocess.TimeoutExpired),
        ):
            gfhs._run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock(
                ar02_reap_dir
            )
        assert len(spawned_handles) == 2
        assert all(proc.poll() is not None for proc in spawned_handles)
    finally:
        for proc in spawned_handles:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2.0)


def test_gate4_speed_guide_documents_per_signal_hermetic_defaults() -> None:
    """gate4-speed-guide.md states per-signal independent hermetic defaults under VERIFY_SH_ACTIVE=1 and pytest."""
    text = SPEED_GUIDE_PATH.read_text(encoding="utf-8")
    assert "VERIFY_SH_ACTIVE=1" in text
    assert "D3NEXUS_HOST_LOAD_MAX" in text
    assert "D3NEXUS_HOST_MEMORY_GATE" in text
    assert "independently" in text
    assert "specific variable" in text

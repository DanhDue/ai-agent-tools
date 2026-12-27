"""One epic shows each changed message, and the kit registers the epic (epic claim_evidence_rules).

Covers BDD Scenarios:
- CER-ST-03: one epic shows each changed message from render to the gate
- CER-ST-04: the epic is registered for every full run and announced
- CER-AR-03: the longer rules keep every link and every size limit

Each step of the walk runs the real script of the kit as a program in one repository. A
stand-in for each agent program and for the keychain tool records a start, and there must be
none. Everything lies below the `tmp_path` of the test, which also holds the home.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

import dtrp_support as ds
import vint_support

KIT = Path(__file__).resolve().parents[1]
RESUME = KIT / "scripts" / "resume_context.py"
RUNNER = KIT / "scripts" / "safe_command_runner.py"
GATE = KIT / "skills/quality_check/resources/scripts/verify_polyglot_registry.py"
REGISTRY = ".agents/quality/check_quality.json"
FIRST_TASK = ds.STEMS[0]
HAND_CARD = f"{ds.FEATURES_PATH}/task_90_by_hand.md"
HAND_CARD_TEXT = (
    '---\nid: "task_90_by_hand"\nstatus: "todo"\npriority: "high"\nassignee: null\n'
    f'epic: "{ds.EPIC}"\nlabels: ["{ds.EPIC}"]\norder: "a90"\n---\n\n'
    "# Task 90: by hand\n\nA card that a person wrote.\n"
)
# The tests start in a script that the kit cannot read, so no pytest command names them.
QUALITY = {
    REGISTRY: {
        "schema_version": 1,
        "providers": [
            {
                "id": "py-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    },
    ".agents/quality/python-quality.json": {
        "schema_version": 1,
        "capabilities": {
            "test": ["bash", "run_tests.sh"],
            "architecture": ["sh", "-c", "exit 0"],
        },
        "profiles": {"pr": ["test"], "epic": ["test", "architecture"]},
    },
}
SLEEPER = [sys.executable, "-c", "import time; time.sleep(30)"]
RUNNER_WAIT_SECS = 20
HOST_AT_EASE = (
    '{"memorystatus_level": 80, "reclaimable_ram_pct": 80.0,'
    ' "swap_used_gb": 0.0, "swap_free_gb": 50.0}'
)

SECTION = "71"
TITLE = "Claim Evidence Rules"
# The suites that read the working tree also run when only documents changed.
DOCUMENT_SUITES = frozenset(
    {
        "tests/test_cer_design_texts_integration.py",
        "tests/test_cer_work_texts_integration.py",
        "tests/test_cer_end_to_end_integration.py",
    }
)
SUITE_ENTRY = re.compile(
    r'^[ \t]*\(\s*"(\d+)",\s*"([a-z]+)",\s*"([^"]+)",\s*(\d+),\s*(True|False)\s*\)',
    re.MULTILINE,
)
REPORT = "evals/results/2026-12-27-claim-evidence-rules/report.md"
CHANGELOG_TERMS = ("test_suite_capabilities", "GATE_NOTE", "render")

IMPLEMENTATION = "skills/dev-implementation/SKILL.md"
IMPLEMENTATION_WORD_LIMIT = 4470
# The skill files that this epic changes (`git diff --name-only acf7203a..HEAD -- skills`).
CHANGED_SKILL_FILES = (
    "skills/cross-model-review/references/review-triage.md",
    "skills/dev-brainstorming/SKILL.md",
    "skills/dev-brainstorming/references/grounding-and-self-review.md",
    "skills/dev-designer/references/design-grounding-checklists.md",
    "skills/dev-designer/references/task-template-examples.md",
    IMPLEMENTATION,
    "skills/dispatching-parallel-agents/SKILL.md",
    "skills/flutter-ui-audit/SKILL.md",
    "skills/python-quality-check/references/python-capability-contract.md",
    "skills/quality_check/references/provider-registry-contract.md",
    "skills/security-audit/SKILL.md",
    "skills/systematic-debugging/SKILL.md",
    "skills/test-driven-development/SKILL.md",
    "skills/test-driven-development/writing-good-tests.md",
    "skills/verification-before-completion/SKILL.md",
    "skills/writing-plans/SKILL.md",
    "skills/writing-plans/plan-document-reviewer-prompt.md",
)
FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"\]\(([^)\s]+)")
HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*$", re.MULTILINE)
EXTERNAL = ("http://", "https://", "mailto:")


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test, and each process it starts, away from the host."""
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    for name in (
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
    ):
        monkeypatch.setenv(name, "0")
    for name in (
        *vint_support.AMBIENT_GIT,
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "D3NEXUS_KIT",
        "D3N_SAFE_RUNNER_HELD_DIR",
        "WORKSPACE_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setenv("D3N_TEST_SLOT_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("D3N_SIMULATE_HOST_METRICS", HOST_AT_EASE)
    monkeypatch.setenv("D3N_MAX_PGID_RSS_MB", "1500")


def stand_in_programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a recording stand-in for each agent program first on `PATH`; return its log."""
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    started = stubs / "started"
    for name in ("claude", "codex", "kiro-cli", "agy", "gemini", "security"):
        program = stubs / name
        program.write_text(
            f"#!/bin/sh\necho {name} >> {shlex.quote(str(started))}\nexit 97\n",
            encoding="utf-8",
        )
        program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ['PATH']}")
    return started


def demo_repo(tmp_path: Path) -> Path:
    """The demo epic on `epic/demo` of a Python repository; one module changed since `main`."""
    repo = ds.make_design_repo(
        tmp_path,
        base_files={
            ".gitignore": "build/\n.worktrees/\n.devtool/state/\n.devtool/logs/\n",
            **{path: json.dumps(data) for path, data in QUALITY.items()},
            "run_tests.sh": "exit 0\n",
            "pytest.ini": "[pytest]\npythonpath = src\n",
            "src/app/store.py": "VALUE = 1\n",
            "tests/test_store.py": (
                "from app.store import VALUE\n\n\n"
                "def test_value() -> None:\n    assert VALUE == 1\n"
            ),
        },
    )
    vint_support.commit(
        repo, "[DEMO] Change the store", {"src/app/store.py": "VALUE = 2\n"}
    )
    return repo


def brief(repo: Path) -> subprocess.CompletedProcess[str]:
    """The brief of the first task for the implementer, as `resume_context.py` prints it."""
    return subprocess.run(
        [
            sys.executable,
            str(RESUME),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-implementer",
            "--epic",
            ds.EPIC,
            "--task",
            FIRST_TASK,
        ],
        cwd=repo,
        env={**os.environ, "WORKSPACE_ROOT": str(repo)},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def run_that_takes_too_long(repo: Path) -> tuple[int, str]:
    """Exit code and stderr of the safe runner on a command that outlasts its second."""
    with subprocess.Popen(
        [sys.executable, str(RUNNER), "--wall-timeout-secs", "1", "--", *SLEEPER],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            _, stderr = proc.communicate(timeout=RUNNER_WAIT_SECS)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    return proc.returncode, stderr


def test_cer_st_03_one_epic_shows_each_changed_message_from_render_to_the_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[CER-ST-03] [Tier C - Integration] one epic shows each changed message from render to the gate."""
    started = stand_in_programs(tmp_path, monkeypatch)
    repo = demo_repo(tmp_path)
    vint_support.write_files(repo, {HAND_CARD: HAND_CARD_TEXT})

    # 1. render keeps the card of a person, names it and exits 0.
    rendered = vint_support.run_script("sync_task_status", "render", ds.EPIC, cwd=repo)

    assert rendered.returncode == 0, (
        f"render exited {rendered.returncode}: {rendered.stderr}"
    )
    kept = (
        f"Kept: {HAND_CARD} has the label of epic {ds.EPIC}, "
        "but git has no record of it in the epic folder"
    )
    assert kept in rendered.stdout.splitlines(), (
        f"render does not name the card: {rendered.stdout!r}"
    )
    assert (repo / HAND_CARD).read_text(encoding="utf-8") == HAND_CARD_TEXT, (
        "render changed the card"
    )

    # 2. readiness stops and names the same card.
    ready = ds.readiness(repo)

    assert ready.returncode == 1, (
        f"readiness exited {ready.returncode}: {ready.stdout!r}"
    )
    [count] = [
        line for line in ready.stdout.splitlines() if "task mirror count" in line
    ]
    assert "without an epic file: task_90_by_hand.md (" in count, (
        f"readiness does not name the card: {count!r}"
    )

    # 3. The brief names the file of the epic folder, not the copy.
    prompt = brief(repo)

    assert prompt.returncode == 0, (
        f"the brief exited {prompt.returncode}: {prompt.stderr!r}"
    )
    block = (
        "TASK FILE AND CHECKS:"
        + prompt.stdout.split("TASK FILE AND CHECKS:", 1)[-1].split("\n\n", 1)[0]
    )
    task_file = f"{ds.EPIC_PATH}/{FIRST_TASK}.md"
    assert f"- Task file: {task_file}." in block, (
        f"the brief does not name {task_file}: {block!r}"
    )
    assert f"{ds.FEATURES_PATH}/{FIRST_TASK}.md" not in block.replace(
        f"{ds.FEATURES_PATH}/ follows it", ""
    ), f"the brief names the copy as the task file: {block!r}"

    # 4. The safe runner stops the command and says how to give it more time.
    code, stderr = run_that_takes_too_long(repo)

    assert code == 124, f"the safe runner exited {code}: {stderr!r}"
    [killed] = [line for line in stderr.splitlines() if "KILLED: PGID " in line]
    raise_it = (
        f"To raise the limit: python3 {shlex.quote(str(RUNNER.resolve()))} "
        "--profile raw --wall-timeout-secs <seconds> -- <command>"
    )
    assert "exceeded 1.0s wall timeout" in killed and killed.endswith(raise_it), (
        f"the line differs: {killed!r}"
    )

    # 5. The epic gate says once which tests it did not run, and the verdict stays PASS.
    gate = subprocess.run(
        [
            sys.executable,
            str(GATE),
            REGISTRY,
            "--profile",
            "epic",
            "--base-ref",
            "main",
            "--execute",
            "--compact",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    lines = gate.stdout.splitlines()

    assert gate.returncode == 0, (
        f"the gate exited {gate.returncode}: {gate.stdout!r}{gate.stderr!r}"
    )
    notes = [line for line in lines if line.startswith("GATE_NOTE: ")]
    assert len(notes) == 1, f"expected one GATE_NOTE line: {gate.stdout!r}"
    assert "tests/test_store.py" in notes[0], (
        f"the note does not name the test: {notes[0]!r}"
    )
    assert lines[-1] == "GATE_VERDICT: PASS", f"the verdict changed: {gate.stdout!r}"
    assert not started.exists(), (
        f"an agent program started: {started.read_text(encoding='utf-8')}"
    )


def report_facts() -> dict[str, int]:
    """The counts that the change log repeats, read from the report of the measurement."""
    report = (KIT / REPORT).read_text(encoding="utf-8")
    results = Counter(
        re.findall(r"^\| R\d+ \| (better|no difference|worse) \|", report, re.MULTILINE)
    )
    runs = re.search(
        r"(\d+) runs with the old texts and (\d+) with the new ones", report
    )
    assert runs is not None and runs[1] == runs[2], (
        "the report gives no equal number of runs"
    )
    return {
        "runs": int(runs[1]),
        "cases": len(set(re.findall(r"^### (s\d+-[\w-]+)$", report, re.MULTILINE))),
        "better": results["better"],
        "no difference": results["no difference"],
        "worse": results["worse"],
        "no case": len(re.findall(r"^- R\d+: the whole rule$", report, re.MULTILINE)),
    }


def test_cer_st_04_the_epic_is_registered_for_every_full_run_and_announced() -> None:
    """[CER-ST-04] [Tier C - Integration] the epic is registered for every full run and announced."""
    verify = (KIT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    entries = SUITE_ENTRY.findall(verify)
    # A file that is new and not yet committed counts as well as one that git tracks.
    listed_by_git = subprocess.run(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "tests/test_cer_*_integration.py",
        ],
        cwd=KIT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    suites = sorted(listed_by_git)

    assert len(suites) == 8, f"expected the eight suites of the epic: {suites}"
    assert sorted(entry for entry in entries if entry[0] == SECTION) == [
        (SECTION, "pytest", path, "20", str(path in DOCUMENT_SUITES)) for path in suites
    ], f"section {SECTION} of verify.sh does not hold the eight suites"
    registered = Counter(entry[2] for entry in entries if entry[2] in suites)
    assert registered == Counter(suites), (
        f"a suite is registered twice or in another section: {registered}"
    )
    assert f"# {SECTION}. {TITLE} suites" in verify, (
        f"section {SECTION} has no title {TITLE!r}"
    )

    # Everything newer than 1.49.0: "Unreleased", and after the release its version.
    changelog = (KIT / "CHANGELOG.md").read_text(encoding="utf-8")
    newer = changelog.split("\n## 1.49.0 ", 1)[0]
    assert [term for term in CHANGELOG_TERMS if term not in newer] == [], (
        "the change log does not name the epic"
    )
    facts = report_facts()
    measured = (
        f"{facts['cases']} cases with {facts['runs']} runs of each version: "
        f"{facts['better']} rules better, {facts['no difference']} without a difference, "
        f"{facts['worse']} worse, and {facts['no case']} rules without a case"
    )
    assert measured in newer, (
        f"the change log does not repeat the numbers of the report: {measured!r}"
    )


def anchors_of(path: Path) -> set[str]:
    """The anchors that the headings of a Markdown file give, as GitHub makes them."""
    assert not path.name.endswith(".vi.md"), (
        f"{path.name} is a mirror that no test opens"
    )
    text = FENCE.sub("", path.read_text(encoding="utf-8"))
    seen: Counter[str] = Counter()
    anchors: set[str] = set()
    for heading in HEADING.findall(text):
        slug = re.sub(r"[^\w\- ]", "", heading.replace("`", "").lower()).replace(
            " ", "-"
        )
        anchors.add(slug if not seen[slug] else f"{slug}-{seen[slug]}")
        seen[slug] += 1
    return anchors


def links_that_lead_nowhere(relative: str) -> list[str]:
    """Relative links of a file whose file, or whose heading for the anchor, is missing."""
    source = KIT / relative
    prose = CODE_SPAN.sub("", FENCE.sub("", source.read_text(encoding="utf-8")))
    broken: list[str] = []
    for link in LINK.findall(prose):
        if link.startswith(EXTERNAL) or "<" in link:
            continue
        name, _, anchor = link.partition("#")
        target = (source.parent / name).resolve() if name else source
        if not target.exists():
            broken.append(f"{relative}: {link} (no file)")
        elif anchor and target.suffix == ".md" and anchor not in anchors_of(target):
            broken.append(f"{relative}: {link} (no heading)")
    return broken


def frontmatter_keys(relative: str) -> list[str]:
    """The keys at the left margin of the frontmatter of a file."""
    text = (KIT / relative).read_text(encoding="utf-8")
    block = text.split("---\n", 2)[1] if text.startswith("---\n") else ""
    return re.findall(r"^([A-Za-z_][\w-]*):", block, re.MULTILINE)


def test_cer_ar_03_the_longer_rules_keep_every_link_and_every_size_limit() -> None:
    """[CER-AR-03] [Tier C - Integration] the longer rules keep every link and every size limit."""
    missing = [path for path in CHANGED_SKILL_FILES if not (KIT / path).is_file()]
    assert missing == [], f"a changed skill file is not there: {missing}"

    broken = [
        link for path in CHANGED_SKILL_FILES for link in links_that_lead_nowhere(path)
    ]
    assert broken == [], f"links that lead nowhere: {broken}"

    words = len((KIT / IMPLEMENTATION).read_text(encoding="utf-8").split())
    assert words <= IMPLEMENTATION_WORD_LIMIT, (
        f"{IMPLEMENTATION} holds {words} words, limit {IMPLEMENTATION_WORD_LIMIT}"
    )

    skills = [path for path in CHANGED_SKILL_FILES if path.endswith("/SKILL.md")]
    assert skills, "the list holds no SKILL.md"
    wrong = {
        path: keys
        for path in skills
        if (keys := frontmatter_keys(path)) != ["name", "description"]
    }
    assert wrong == {}, (
        f"the frontmatter of a SKILL.md has other keys than name and description: {wrong}"
    )

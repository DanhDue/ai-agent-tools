"""Task 10 of reviewer_isolation: the texts of the kit name the new commands and reasons.

Covers BDD Scenarios:
- RVI-HP-11: the texts name the new commands and reasons where an agent needs them
- RVI-AR-11: the reviewer instructions explain the sandbox and the texts keep their limits
- RVI-FR-14: no text keeps an instruction that the epic made wrong
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

import rvi_support

KIT = rvi_support.KIT

FINISHING = "skills/finishing-a-development-branch/SKILL.md"
DEV_IMPLEMENTATION = "skills/dev-implementation/SKILL.md"
ORCHESTRATION_ROLES = "skills/dev-lifecycle/references/orchestration-roles.md"
CHECK_QUOTA = "skills/check-quota/SKILL.md"
DEV_CONFIG = "skills/dev-config/SKILL.md"
QUICK_GUIDE = "docs/dev-config-quick-guide.en.md"
CROSS_MODEL_REVIEW = "skills/cross-model-review/SKILL.md"
PRINCIPAL_REVIEW = "skills/principal-review/SKILL.md"
SPEED_GUIDE = "skills/quality_check/references/gate4-speed-guide.md"
EXTERNAL_PROMPT = "skills/dev-implementation/references/external-review-prompt.md"
PRINCIPAL_PROMPT = "skills/principal-review/references/principal-review-prompt.md"
DEV_LIFECYCLE = "skills/dev-lifecycle/SKILL.md"
CRITICAL_RULES = "rules/CRITICAL_RULES.md"

ARCHIVE = "archive-done --epic-dir <epic_dir>"
SANDBOX_SENTENCE = (
    "Reviewers of `claude` and `kiro` run in the macOS sandbox, so a caller that is in a "
    "sandbox itself skips them with `sandbox unavailable: <cause>`; runtime quota, auth, "
    "disabled-account, or unentitled-model failures advance"
)
REVIEWER_NOTE = (
    "You may run in a macOS sandbox that lets you write to your working folder only. "
    "A command that fails with `Operation not permitted`, or a test that fails with "
    "`sandbox unavailable`, shows a limit of this review and is not a finding."
)

# What each text must name, as `(path, strings)`; a string is looked for after the whitespace is collapsed.
EXPECTED_NAMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        FINISHING,
        (
            f"delegate `{ARCHIVE}`",
            f'python3 "$SYNC_SCRIPT" {ARCHIVE}',
            "`land` sets added rows of `.devtool/*LEDGER.md` aside and puts them back itself",
            "`the ledger rows cannot be set aside`, follow its message and never discard a row",
            "| `3`, ledger rows of an earlier landing wait |",
            "| A landing was killed before it put the rows back |",
            'Run `python3 "$INTEGRATE" restore-ledgers --base <base-branch>`, then land again.',
            "Do the same after a landing that warns `run restore-ledgers`",
        ),
    ),
    (DEV_IMPLEMENTATION, (f"sync_task_status.py {ARCHIVE}",)),
    (ORCHESTRATION_ROLES, (f"Executes Stage 4 `{ARCHIVE}`",)),
    (
        CHECK_QUOTA,
        (
            "| `check-quota --stop` | Stop the Quota Dashboard web server that listens on the "
            "port; browsers and other programs keep running |",
        ),
    ),
    (
        DEV_CONFIG,
        (
            "Kiro alias `kiro-sol` (`gpt-5.6-sol`, efforts `low`/`medium`/`high`/`xhigh`): "
            "in the catalogue, in no preset.",
            "`quota-check` and the reviewer preflight ask Kiro for its models and refuse a "
            "bound model that the plan lacks with `model not offered: <id>`.",
            "`resolve --mode read-only --format argv` prints a Kiro command that starts "
            "through `scripts/reviewer_sandbox.py`, because Kiro has no read-only mode. "
            "Run it as printed.",
        ),
    ),
    (QUICK_GUIDE, ("`kiro-sol`: `low|medium|high|xhigh`",)),
    (CROSS_MODEL_REVIEW, (SANDBOX_SENTENCE,)),
    (PRINCIPAL_REVIEW, (SANDBOX_SENTENCE,)),
    (
        SPEED_GUIDE,
        (
            "cleanup guidance. `worktree-gc` keeps a worktree in the bucket "
            "`IN_USE_PROTECTED` while a process uses it and for 6 hours after its last "
            "commit; `--quiet-hours <n>` changes the second limit, and `0` turns it off.",
        ),
    ),
)


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME` and `REAL_HOME` of every test lie under its `tmp_path`."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])


def _text(relative: str) -> str:
    return (KIT / relative).read_text(encoding="utf-8")


def _flat(relative: str) -> str:
    """The text of a file with every run of whitespace collapsed to one space."""
    return " ".join(_text(relative).split())


def _stage4_brief() -> str:
    """The brief of the `stage4-integrator`, read from `scripts/resume_context.py` of this repository.

    The file is loaded by its path. `scripts/` is on the module path only while it loads.
    """
    spec = importlib.util.spec_from_file_location(
        "resume_context_of_the_kit", KIT / "scripts" / "resume_context.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(KIT / "scripts"))
        patch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
    return " ".join(module._BRIEF_ROLE_CONTRACTS["stage4-integrator"][0].split())


def _tracked_texts(tmp_path: Path) -> list[str]:
    """The tracked English `*.md` files below `skills/`, `rules/` and `docs/`, without reports and plans."""
    done = subprocess.run(
        ["git", "ls-files", "-z", "--", "skills", "rules", "docs"],
        cwd=KIT,
        env=rvi_support.environment(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    names = [name for name in done.stdout.split("\0") if name]
    return [
        name
        for name in names
        if name.endswith(".md")
        and not name.endswith(".vi.md")
        and not name.startswith(("docs/reports/", "docs/superpowers/"))
    ]


def _stale(name: str, text: str) -> list[str]:
    """What `text` of the file `name` still says that the epic made wrong."""
    found: list[str] = []
    if "merge/copy those rows onto the branch" in " ".join(text.split()):
        found.append(f"{name}: advises to copy foreign rows onto the branch")
    for number, line in enumerate(text.splitlines(), start=1):
        for match in re.finditer(r"archive-done", line):
            if not re.search(r"--(?:epic-dir|all)(?![\w-])", line[match.end() :]):
                found.append(f"{name}:{number}: archive-done without an epic")
    return found


def test_rvi_hp_11_the_texts_name_the_new_commands_and_reasons_where_an_agent_needs_them() -> (
    None
):
    """[RVI-HP-11] [Tier C - Integration] the texts name the new commands and reasons where an agent needs them."""
    missing = [
        f"{path}: {name}"
        for path, names in EXPECTED_NAMES
        for name in names
        if name not in _flat(path)
    ]
    if ARCHIVE not in _stage4_brief():
        missing.append(
            f"scripts/resume_context.py (stage4-integrator brief): {ARCHIVE}"
        )
    assert not missing, "\n".join(missing)


def test_rvi_ar_11_the_reviewer_instructions_explain_the_sandbox_and_the_texts_keep_their_limits() -> (
    None
):
    """[RVI-AR-11] [Tier C - Integration] the reviewer instructions explain the sandbox and the texts keep their limits."""
    problems: list[str] = []
    for path in (EXTERNAL_PROMPT, PRINCIPAL_PROMPT):
        flat = _flat(path)
        if "Operation not permitted" not in flat or "is not a finding" not in flat:
            problems.append(f"{path}: does not explain a refused command")
        if REVIEWER_NOTE not in flat:
            problems.append(f"{path}: lacks the paragraph on the macOS sandbox")
        paragraph = next(
            (part for part in _text(path).split("\n\n") if "macOS sandbox" in part), ""
        )
        if "$" in paragraph:
            problems.append(
                f"{path}: the paragraph holds a `$`, which the prompt template would read"
            )
    for path, limit in ((DEV_IMPLEMENTATION, 4470), (DEV_LIFECYCLE, 2495)):
        words = len(_text(path).split())
        if words > limit:
            problems.append(f"{path}: {words} words > {limit}")
    size = len(_text(CRITICAL_RULES).encode("utf-8"))
    if size > 8192:
        problems.append(f"{CRITICAL_RULES}: {size} bytes > 8192")
    assert not problems, "\n".join(problems)


def test_rvi_fr_14_no_text_keeps_an_instruction_that_the_epic_made_wrong(
    tmp_path: Path,
) -> None:
    """[RVI-FR-14] [Tier C - Integration] no text keeps an instruction that the epic made wrong."""
    names = _tracked_texts(tmp_path)
    assert FINISHING in names, "the search does not reach the tracked texts"
    incomplete = [problem for name in names for problem in _stale(name, _text(name))]
    assert not incomplete, "\n".join(incomplete)


def test_the_search_for_stale_instructions_reads_whole_options_and_wrapped_phrases() -> (
    None
):
    """A longer option does not stand for `--all`, and a phrase that wraps over two lines is still found."""
    without_epic = ["a.md:1: archive-done without an epic"]
    assert _stale("a.md", "run archive-done --allow-open-epic demo") == without_epic
    assert _stale("a.md", "run archive-done --epic-dirs demo") == without_epic
    assert _stale("a.md", "run archive-done --epic-dir demo") == []
    assert _stale("a.md", "run archive-done --all") == []
    assert _stale("a.md", "merge/copy those rows\n  onto the branch") == [
        "a.md: advises to copy foreign rows onto the branch"
    ]


def test_reading_the_brief_leaves_the_scripts_folder_off_the_module_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The brief comes from the file of this repository, and the search path is the same afterwards."""
    scripts = str(KIT / "scripts")
    monkeypatch.setattr(sys, "path", [name for name in sys.path if name != scripts])

    brief = _stage4_brief()

    assert ARCHIVE in brief
    assert scripts not in sys.path

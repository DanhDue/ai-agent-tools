"""Shared support for the design-time risk tests: the fixture repository and the valid feature HLD.

Everything is built inside the `tmp_path` of the calling test. The module uses the
standard library and `vint_support` only; kit scripts run as subprocesses or, where a helper
calls one of their functions, are loaded in-process by path.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from types import ModuleType
from typing import Any
from typing import Self
from unittest import mock

import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
READINESS = (
    KIT_ROOT / "skills/dev-implementation/resources/scripts/check_epic_readiness.py"
)
EPIC = "demo"
EPIC_PATH = f".devtool/epic/{EPIC}"
FEATURES_PATH = ".devtool/features"
STEMS = ("task_01_alpha", "task_02_beta", "task_03_gamma")
# Each default task has a RED row and allows only a new test file, so the design check
# prints one "RED row has no production file to fail on" warning per task, and readiness
# relays each of them as an R1 WARN line.
DEFAULT_DESIGN_WARNINGS = len(STEMS)
SCENARIO_TIERS = (
    ("DEMO-HP-01", "Tier A - Unit"),
    ("DEMO-HP-02", "Tier C - Integration"),
    ("DEMO-HP-03", "Tier A - Unit"),
)
LCD_TITLES = ("Cache key shape", "Retry budget", "Log format")
DEFAULT_LCD_TASKS = (
    "`task_01_alpha.md`",
    "`task_02_beta.md`",
    "none — documentation only",
)
DEFAULT_BASE_FILES = {
    "tool.py": "def run():\n    pass\n",
    "README.md": "# Demo\n",
    "scripts/verify.sh": "#!/bin/sh\nexit 0\n",
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "src/fmt.py": "def show(value):\n    return str(value)\n",
    "tests/test_calc.py": "def test_add():\n    assert 1 + 1 == 2\n",
}
HANDOFF = """# Handoff: demo

## Table of Contents

- [Status](#status)

## Status

- **Design commit**: `{design_commit}`
"""


def feature_hld(
    *,
    kind: str | None = "feature",
    design_model: str | None = "claude-opus-5-5",
    lcd_tasks: Sequence[str] = DEFAULT_LCD_TASKS,
    status: str = "Planned",
    append: str = "",
) -> str:
    """The valid feature HLD; `None` drops the Change kind or Design model line."""
    meta = [f"- **Epic name**: {EPIC}", f"- **Status**: {status}"]
    if kind is not None:
        meta.append(f"- **Change kind**: {kind}")
    if design_model is not None:
        meta.append(f"- **Design model**: {design_model}")
    lcds = "".join(
        f"### LCD-{n}: {title}\n\n"
        f"- **Assumption**: The {title.lower()} holds for every caller.\n"
        f"- **If wrong**: The {title.lower()} needs a second design pass.\n"
        f"- **Tasks**: {tasks}\n\n"
        for n, (title, tasks) in enumerate(zip(LCD_TITLES, lcd_tasks), start=1)
    )
    kanban = "".join(
        f"{n}. [Task {n:02d}]({stem}.md)\n" for n, stem in enumerate(STEMS, start=1)
    )
    extra_toc = "".join(
        f"- [{heading}](#{heading.lower().replace(' ', '-')})\n"
        for heading in re.findall(r"^## (.+)$", append, re.MULTILINE)
    )
    return (
        f"# {EPIC} High-Level Design\n\n## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Integration Test Plan](#integration-test-plan)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Observations Addressed](#observations-addressed)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n" + extra_toc + "\n"
        "## Meta Data\n\n" + "\n".join(meta) + "\n\n"
        "## Least-Confident Decisions\n\n" + lcds + "## Integration Test Plan\n\n"
        "Protected paths: scripts/verify.sh\n\n"
        "Integration test roots: tests/\n\n"
        "Integration results: python3 tool.py int -> build/test-results/int.xml\n\n"
        "## Verification Environment\n\nTests run in temporary directories.\n\n"
        "## Observations Addressed\n\nNone.\n\n"
        "## Kanban Tasks Breakdown\n\n" + kanban + append
    )


def bdd_text() -> str:
    """The BDD suite of the fixture epic: one scenario per task."""
    rows = "".join(
        f"| `[{sid}]` | Happy Path | `tool.py` | Scenario {sid} |\n"
        for sid, _ in SCENARIO_TIERS
    )
    blocks = "".join(
        f"### {sid}: Scenario {sid}\n\n```gherkin\n"
        f"Scenario: [{sid}] [{tier}] Scenario {sid}\n"
        "  Given something\n  When something happens\n  Then it passes\n```\n\n"
        for sid, tier in SCENARIO_TIERS
    )
    return (
        f"# {EPIC} BDD Scenarios\n\n## Table of Contents\n\n"
        "- [Coverage Matrix](#coverage-matrix)\n- [Scenarios](#scenarios)\n\n"
        "## Coverage Matrix\n\n"
        "| Scenario ID | Dimension | Target Component | Description |\n"
        "|---|---|---|---|\n" + rows + "\n## Scenarios\n\n" + blocks
    )


def task_text(
    stem: str,
    *,
    allowed: Sequence[str] | None = None,
    blocked_by: Sequence[str] = (),
    labels: Sequence[str] = ("demo",),
    review_tier: str | None = "full",
    mention: str = "",
) -> str:
    """One fixture task; `review_tier=None` drops the line, `mention` is appended to the analysis."""
    number = STEMS.index(stem) + 1
    sid, tier = SCENARIO_TIERS[number - 1]
    files = allowed if allowed is not None else (f"tests/test_{stem}.py (new)",)
    allowed_lines = "".join(
        f"- `{path.removesuffix(' (new)')}`{' (new)' if path.endswith(' (new)') else ''}\n"
        for path in files
    )
    tier_line = f'review_tier: "{review_tier}"\n' if review_tier is not None else ""
    label_list = ", ".join(f'"{label}"' for label in labels)
    blockers = (
        "\n## Dependencies & Blockers\n\n"
        + "".join(f"- Blocked by [{b}]({b}.md)\n" for b in blocked_by)
        if blocked_by
        else ""
    )
    return (
        f'---\nid: "{stem}"\nstatus: "todo"\npriority: "high"\nassignee: null\n'
        f'epic: "{EPIC}"\ndueDate: null\ncreated: "2026-12-14T09:10:00Z"\n'
        f'modified: "2026-12-14T09:10:00Z"\ncompletedAt: null\n'
        f'labels: [{label_list}]\norder: "a{number:02d}"\n{tier_line}---\n\n'
        f"# Task {number:02d}: {stem}\n\nEpic: [{EPIC}]({EPIC}.md)\n\nCovers: {sid}\n\n"
        f"## Requirement Analysis\n\nRequirement text for {stem}. {mention}\n\n"
        f"## Files\n\nAllowed files:\n{allowed_lines}\n"
        "Read-only context:\n- `README.md` — context note\n\n"
        f"## Design Rationale\n\nDesign rationale for {stem}.\n\n"
        "## Impact Analysis & Blast Radius\n\n- **Target Files & Symbols**:\n"
        "  - `tool.py`: `run`\n\n"
        f"### BDD SCENARIOS\n\nCovers: {sid}\n\n```gherkin\n"
        f"Scenario: [{sid}] [{tier}] Scenario {sid}\n"
        "  Given something\n  When something happens\n  Then it passes\n```\n\n"
        "## Verification\n\n| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n"
        f"| V1 | RED | `python3 tool.py red{number}` | exit 1 | — |\n"
        f"| V2 | GREEN | `python3 tool.py green{number}` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `mypy tool.py` | exit 0 | — |\n"
        "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |\n\n"
        "## Stop and Report If\n\n- A command fails unexpectedly.\n\n"
        "## Decisions Already Made\n\n- Real grounded decision for tool.py.\n\n"
        "## Definition of Done\n\n- [ ] All checks pass (V2, V3, V4, V5).\n" + blockers
    )


def default_tasks() -> dict[str, str]:
    """The three task mirrors, each full tier and allowing only a new test file."""
    return {
        STEMS[0]: task_text(STEMS[0], mention="Carries LCD-1."),
        STEMS[1]: task_text(STEMS[1], mention="Carries LCD-2.", blocked_by=[STEMS[0]]),
        STEMS[2]: task_text(STEMS[2], blocked_by=[STEMS[1]]),
    }


def make_design_repo(
    tmp_path: Path,
    *,
    hld: str | None = None,
    tasks: Mapping[str, str] | None = None,
    base_files: Mapping[str, str] | None = None,
    packaged: bool = False,
) -> Path:
    """`<tmp_path>/repo` on `epic/demo`: the epic documents and the task mirrors, committed.

    With `packaged=True` the default HLD has Status `Packaged` and a `handoff.md` naming the
    design commit is committed after the documents.
    """
    repo = vint_support.make_repo(
        tmp_path, {**DEFAULT_BASE_FILES, **(base_files or {})}
    )
    vint_support.git(repo, "checkout", "-q", "-b", f"epic/{EPIC}")
    documents: dict[str, str | None] = {
        f"{EPIC_PATH}/{EPIC}.md": hld
        if hld is not None
        else feature_hld(status="Packaged" if packaged else "Planned"),
        f"{EPIC_PATH}/bdd_scenarios.md": bdd_text(),
    }
    for stem, text in (tasks if tasks is not None else default_tasks()).items():
        documents[f"{EPIC_PATH}/{stem}.md"] = text
        documents[f"{FEATURES_PATH}/{stem}.md"] = text.replace(
            f"]({EPIC}.md)", f"](../epic/{EPIC}/{EPIC}.md)"
        )
    design_commit = vint_support.commit(
        repo, "[DEMO] Add the epic documents", documents
    )
    if packaged:
        vint_support.commit(
            repo,
            "[DEMO] Package the epic",
            {f"{EPIC_PATH}/handoff.md": HANDOFF.format(design_commit=design_commit)},
        )
    return repo


def readiness(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run `check_epic_readiness.py demo` in `repo` with the home directories inside its parent."""
    home = repo.parent / "home"
    home.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "REAL_HOME": str(home),
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return subprocess.run(
        [sys.executable, str(READINESS), EPIC, *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


ORACLE_SECTION = (
    "\n## Behaviour Oracle\n\n"
    "- **Oracle**: {oracle}\n"
    "- **Oracle tasks**: {tasks}\n"
    "- **Pinned by**: {pinned}\n"
)


def refactor_hld(
    *,
    kind: str = "refactor",
    oracle: str = "Characterization tests pin the output of calc.",
    tasks: str = "`task_01_alpha.md`",
    pinned: str = "`tests/test_calc.py`",
) -> str:
    """The valid feature HLD changed to a refactor with a `## Behaviour Oracle` section."""
    section = ORACLE_SECTION.format(oracle=oracle, tasks=tasks, pinned=pinned)
    return feature_hld(kind=kind, append=section)


def refactor_tasks(gamma_allowed: Sequence[str] | None = None) -> dict[str, str]:
    """Alpha is the oracle task; beta edits two tracked files and waits for it."""
    alpha, beta, gamma = STEMS
    return {
        alpha: task_text(
            alpha,
            allowed=["tests/test_calc_characterization.py (new)"],
            labels=("demo", "oracle"),
            mention="Carries LCD-1.",
        ),
        beta: task_text(
            beta,
            allowed=["src/calc.py", "src/fmt.py"],
            blocked_by=[alpha],
            mention="Carries LCD-2.",
        ),
        gamma: task_text(
            gamma,
            allowed=gamma_allowed,
            blocked_by=[] if gamma_allowed else [beta],
        ),
    }


def production_change(repo: Path, *, line: str = "# production change") -> str:
    """One commit on the epic branch that appends `line` to `src/calc.py`; returns its SHA."""
    calc = (repo / "src/calc.py").read_text(encoding="utf-8")
    return vint_support.commit(
        repo, "[DEMO] Change calc", {"src/calc.py": calc + line + "\n"}
    )


def commit_critic_record(
    repo: Path,
    *,
    position: str = "no-objection",
    provider: str = "codex",
    profile: str = "default",
    family: str = "openai",
    target: str = "code",
    strongest_objection: str = "none",
    **overrides: Any,
) -> str:
    """Write the critic record of `target` for the current tree, commit it and return the SHA.

    The record is built by `critic_review.build_record` and bound to the critic fingerprint
    of HEAD (code) or the design fingerprint of the working tree (design); `overrides`
    replace fields of the finished record, so a test can store a malformed one.
    """
    critic = vint_support.load_script_module("critic_review")
    bound = (
        critic.critic_tree_fingerprint(repo)
        if target == "code"
        else critic.design_fingerprint(repo, EPIC)
    )
    head = vint_support.git(repo, "rev-parse", "HEAD")
    reply = {
        "candidate_sha": head,
        "position": position,
        "strongest_objection": strongest_objection,
        "assumptions_introduced": [],
        "maintainability_cost": "none material",
        "simpler_alternative": "none",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "none",
    }
    record = critic.build_record(
        reply,
        target=target,
        bound_sha=bound,
        head_sha=head,
        candidate=SimpleNamespace(
            provider=provider, profile=None, model_id=f"{provider}-model", family=family
        ),
        profile=profile,
        design_models=["claude-opus-5-5"],
        design_family=["anthropic"],
        design_model_source="hld",
    )
    record.update(overrides)
    name = critic.CODE_RECORD if target == "code" else critic.DESIGN_RECORD
    return vint_support.commit(
        repo,
        "[DEMO] Record critic review",
        {f"{EPIC_PATH}/{name}": json.dumps(record, indent=2) + "\n"},
    )


AUDIT_META_DATA = "## Meta Data\n\n- **Design model**: claude-opus-5-5\n\n"
AUDIT_PRODUCTION_FILES = {"src/calc.py": "def add(a, b):\n    return a + b\n"}
AUDIT_DOCS_FILES = {"docs/guide.md": "# Guide\n"}
AUDIT_GREEN_ROW = ("V1", "GREEN", "true", "exit 0", "")


def audit_fixture_epic(
    tmp_path: Path,
    *,
    production: bool = True,
    docs_only: bool = False,
    registry: Mapping[str, object] | None = None,
) -> vint_support.FixtureEpic:
    """The audit fixture epic: one done task with committed evidence, the audit passes it.

    The task adds `src/calc.py` when `production` is true; `docs_only` makes it add
    `docs/guide.md` instead, and `production=False` alone leaves it without a changed file.
    The HLD names the Design model `claude-opus-5-5`. With `--critic-not-due` the audit exits
    with code 0 and prints `HUMAN_READ_REQUIRED: no reasons=none`.
    """
    files: Mapping[str, str | None] = {}
    if docs_only:
        files = AUDIT_DOCS_FILES
    elif production:
        files = AUDIT_PRODUCTION_FILES
    task = vint_support.FixtureTask(
        stem="task_01_demo",
        allowed=tuple(files) or tuple(AUDIT_PRODUCTION_FILES),
        rows=(AUDIT_GREEN_ROW,),
        files=files,
        red_na="the change is covered by the audit fixture",
    )
    render = vint_support.hld_text

    def hld_with_design_model(epic_dir: str) -> str:
        heading = "## Integration Test Plan"
        return render(epic_dir).replace(heading, AUDIT_META_DATA + heading, 1)

    with mock.patch.object(vint_support, "hld_text", hld_with_design_model):
        return vint_support.make_fixture_epic(
            tmp_path,
            base_files={"README.md": "demo\n"},
            tasks=[task],
            registry=registry,
        )


LOW_QUOTA = {
    "status": "ACTIVE",
    "gemini5h": {"fraction": 0.01},
    "geminiWeekly": {"fraction": 0.5},
}


def critic_reply(head: str, position: str, objection: str) -> str:
    """A critic reply: one line of prose and the fenced json block of the eight fields."""
    fields = {
        "candidate_sha": head,
        "position": position,
        "strongest_objection": objection,
        "assumptions_introduced": [],
        "maintainability_cost": "none material",
        "simpler_alternative": "none",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "none",
    }
    return f"Reviewed the change.\n\n```json\n{json.dumps(fields, indent=2)}\n```\n"


class StubPool:
    """The agy pool of the stub: the named profiles are acquired in order and never leased."""

    def __init__(self, real: Any, profiles: Sequence[str]) -> None:
        self._real = real
        self.profiles = list(profiles)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def load_pool_config(self, real_home: Path | str | None = None) -> dict[str, Any]:
        return {"pool": [{"profile": name} for name in self.profiles]}

    def detect_host_profile(self) -> None:
        return None

    def acquire(self, owner: Any, **options: Any) -> SimpleNamespace:
        excluded = options.get("exclude_profiles") or ()
        free = [name for name in self.profiles if name not in excluded]
        return SimpleNamespace(
            profile=free[0] if free else None,
            via_ag_run=False,
            owner_id="stub",
            skipped={},
            reason=None,
        )

    def heartbeat(self, *args: Any, **options: Any) -> None:
        return None

    def release(self, *args: Any, **options: Any) -> None:
        return None

    def mark_exhausted(self, *args: Any, **options: Any) -> None:
        return None


class StubProvider:
    """The four override hooks of `run_external_review`, installed for the length of a `with` block.

    Every binary resolves and every quota is sufficient, except those of the providers in `low`
    (the agy pool ignores quota). A call to a provider is appended to `calls` as
    `(provider, profile)` and its argv to `commands`, runs its `callbacks` entry in the repository and returns exit code 0
    with its `outputs` entry, else the reply for `position` and `objection` bound to `HEAD`.
    Every quota read is appended to `quota_reads`.
    """

    def __init__(
        self,
        module: ModuleType,
        *,
        position: str = "no-objection",
        objection: str = "none",
        pool: Sequence[str] = (),
    ) -> None:
        self.module = module
        self.position = position
        self.objection = objection
        self.low: set[str] = set()
        self.outputs: dict[str, str] = {}
        self.callbacks: dict[str, Callable[[Path], None]] = {}
        self.calls: list[tuple[str, str]] = []
        self.commands: list[list[str]] = []
        self.quota_reads: list[str] = []
        self.pool = StubPool(module._load_pool_module(), pool)
        self._stack = contextlib.ExitStack()

    def __enter__(self) -> Self:
        hooks = {
            "_launcher_override": self._launch,
            "_quota_fetcher_override": self._fetch,
            "_binary_resolver_override": lambda cli: f"/stub/bin/{cli}",
            "_pool_override": self.pool,
        }
        for name, hook in hooks.items():
            self._stack.enter_context(mock.patch.object(self.module, name, hook))
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._stack.close()

    def _fetch(self, cli: str, profile: str | None = None) -> dict[str, Any]:
        self.quota_reads.append(cli)
        return dict(LOW_QUOTA) if cli in self.low else {}

    def _launch(
        self, cmd: Sequence[str], *, cwd: Path, profile: str, **_: Any
    ) -> tuple[int, str, str]:
        name = Path(cmd[0]).name
        provider = "kiro" if name.startswith("kiro") else name
        self.calls.append((provider, profile))
        self.commands.append(list(cmd))
        if provider in self.callbacks:
            self.callbacks[provider](Path(cwd))
        if provider in self.outputs:
            return 0, self.outputs[provider], ""
        head = vint_support.git(Path(cwd), "rev-parse", "HEAD")
        return 0, critic_reply(head, self.position, self.objection), ""


STATE_PATH = ".devtool/state"


def full_auto_module() -> ModuleType:
    """`scripts/full_auto_mode.py`, loaded by its path and cached under its module name."""
    path = KIT_ROOT / "scripts" / "full_auto_mode.py"
    cached = sys.modules.get("full_auto_mode")
    if cached is not None and Path(str(cached.__file__)).resolve() == path:
        return cached
    spec = importlib.util.spec_from_file_location("full_auto_mode", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["full_auto_mode"] = module
    spec.loader.exec_module(module)
    return module


def arm_full_auto(repo: Path) -> None:
    """Arm Full Auto Mode for `demo` in `repo`; the state files are written under `repo`."""
    full_auto_module().arm_full_auto(repo, epics=[EPIC], base_branch="main")


def full_auto_state(repo: Path) -> dict[str, Any]:
    """The Full Auto state file of `repo`."""
    path = repo / STATE_PATH / "full_auto_mode.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    return state


def decision_ledger(repo: Path) -> list[dict[str, Any]]:
    """The entries of the decision ledger of `demo`; empty while no ledger file exists."""
    path = repo / STATE_PATH / f"full_auto_decisions.{EPIC}.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def pending_decision(repo: Path) -> dict[str, Any] | None:
    """The pending decision the state envelope holds for `demo`, or None."""
    path = repo / STATE_PATH / "pending_decision.json"
    if not path.is_file():
        return None
    entry = json.loads(path.read_text(encoding="utf-8"))["decisions"].get(EPIC)
    return dict(entry) if entry is not None else None


CRITIC_RECORD_PATH = f"{EPIC_PATH}/critic_review.json"
CRITIC_SUBJECT = "[DEMO] Record critic review"
CRITIC_OBJECTION = "src/calc.py:4 retries forever"
RUNNER_IGNORE = "build/\n.worktrees/\n.devtool/state/\n.devtool/logs/\n"
VERIFIER_DISPATCH = "dispatch gate4-verifier"
FIXER_COMMIT = "fixer commit src/calc.py"
FAST_PATH_REBIND = "fast-path rebind"
LIFECYCLE_SCRIPTS = KIT_ROOT / "skills/dev-lifecycle/resources/scripts"


def lifecycle_runner_module() -> ModuleType:
    """`lifecycle_runner`, imported by name once its directory and the review scripts are on `sys.path`."""
    for directory in (LIFECYCLE_SCRIPTS, vint_support.DI_SCRIPTS):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    return importlib.import_module("lifecycle_runner")


def write_critic_record(
    repo: Path, *, position: str = "no-objection", objection: str = "none"
) -> Path:
    """Write the schema-valid code record of the tree at HEAD, bound to its critic fingerprint; no commit."""
    critic = vint_support.load_script_module("critic_review")
    head = vint_support.git(repo, "rev-parse", "HEAD")
    reply, reason = critic.parse_reply(critic_reply(head, position, objection), head)
    assert reply is not None, reason
    record = critic.build_record(
        reply,
        target="code",
        bound_sha=critic.critic_tree_fingerprint(repo),
        head_sha=head,
        candidate=SimpleNamespace(
            provider="codex", profile=None, model_id="codex-model", family="openai"
        ),
        profile="default",
        design_models=["claude-opus-5-5"],
        design_family=["anthropic"],
        design_model_source="hld",
    )
    path = repo / CRITIC_RECORD_PATH
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def write_audit_receipt(
    repo: Path, *, human_read: bool, reasons: Sequence[str]
) -> Path:
    """Write `build/quality/epic_audit.json` bound to the Gate 4 code-tree fingerprint at HEAD."""
    registry = vint_support.load_script_module("verify_polyglot_registry")
    path = repo / "build" / "quality" / "epic_audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    receipt = {
        "result": "PASS",
        "human_read": human_read,
        "reasons": list(reasons),
        "code_tree_sha": registry.compute_code_tree_fingerprint(repo),
    }
    path.write_text(json.dumps(receipt), encoding="utf-8")
    return path


class RecordingSubprocess:
    """The `subprocess` module of the runner: each command line is recorded, a critic run is answered by `critic`."""

    def __init__(
        self,
        commands: list[str],
        critic: Callable[[Path], subprocess.CompletedProcess[str]],
    ) -> None:
        self.commands = commands
        self.critic = critic

    def __getattr__(self, name: str) -> Any:
        return getattr(subprocess, name)

    def run(
        self, cmd: Sequence[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        words = [str(part) for part in cmd]
        self.commands.append(" ".join(words))
        if "--kind" in words and words[words.index("--kind") + 1 :][:1] == ["critic"]:
            return self.critic(Path(kwargs["cwd"]))
        return subprocess.run(cmd, *args, **kwargs)


class CriticRunner:
    """A `LifecycleRunner` on the design fixture repository after Cross-Model Review convergence.

    The epic branch holds a production change and no critic record. Inside a `with` block the
    runner's `subprocess.run` appends each command line to `commands`; a critic run exits with
    `critic_exit` and, for exit 0, writes the record of `position` and `objection` without
    committing it, else prints `message` to stderr. The fast-path rebind appends
    `FAST_PATH_REBIND` and declines; each verifier dispatch appends `VERIFIER_DISPATCH` and
    answers the next of `verdicts`; the fixer commits a change to `src/calc.py` and appends
    `FIXER_COMMIT`.
    """

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.module = lifecycle_runner_module()
        config = self.module.RunnerConfig(base_branch="main")
        self.runner = self.module.LifecycleRunner(
            root=repo, epic_slug=EPIC, config=config
        )
        self.commands: list[str] = []
        self.critic_exit = 0
        self.position = "no-objection"
        self.objection = "none"
        self.message = ""
        self.verdicts = ["PASS"]
        self._stack = contextlib.ExitStack()

    def __enter__(self) -> Self:
        recorder = RecordingSubprocess(self.commands, self._critic)
        self._stack.enter_context(
            mock.patch.object(self.module, "subprocess", recorder)
        )
        self._stack.enter_context(
            mock.patch.object(self.runner.dispatcher, "dispatch", self._verify)
        )
        self._stack.enter_context(
            mock.patch.object(self.runner, "_apply_code_fixes", self._fix)
        )
        self._stack.enter_context(
            mock.patch.object(self.runner, "_try_fast_path_gate4_rebind", self._rebind)
        )
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._stack.close()

    @property
    def critic_commands(self) -> list[int]:
        """Indexes of the recorded critic runs."""
        return [i for i, line in enumerate(self.commands) if "--kind critic" in line]

    def _critic(self, cwd: Path) -> subprocess.CompletedProcess[str]:
        if self.critic_exit == 0:
            write_critic_record(cwd, position=self.position, objection=self.objection)
        return subprocess.CompletedProcess(
            ["run_external_review.py"], self.critic_exit, "", self.message
        )

    def _verify(
        self, *, cli: str, args: Sequence[str], prompt: str
    ) -> tuple[int, str, str]:
        self.commands.append(VERIFIER_DISPATCH)
        verdict = self.verdicts.pop(0)
        passed = verdict == "PASS"
        body = {
            "candidate_sha": vint_support.git(self.repo, "rev-parse", "HEAD"),
            "verdict": verdict,
            "audit_exit": 0 if passed else 1,
            "quality_check_report": "pass" if passed else "fail",
            "failures": [] if passed else ["lint: failed"],
        }
        return 0, f"```json\n{json.dumps(body)}\n```\n", ""

    def _rebind(self) -> tuple[bool, str]:
        self.commands.append(FAST_PATH_REBIND)
        return False, "declined by the stub"

    def _fix(self, *args: Any, **kwargs: Any) -> bool:
        self.commands.append(FIXER_COMMIT)
        production_change(self.repo, line="# fixed")
        return True


def make_critic_runner(tmp_path: Path) -> CriticRunner:
    """The design fixture repository with a production change committed, and a runner on it."""
    repo = make_design_repo(tmp_path, base_files={".gitignore": RUNNER_IGNORE})
    production_change(repo)
    return CriticRunner(repo)

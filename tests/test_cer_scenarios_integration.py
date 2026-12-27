"""Integration tests for the scenario runner of the epic `claim_evidence_rules`.

Covers BDD scenarios:
- CER-HP-01
- CER-HP-02
- CER-HP-03
- CER-EC-01
- CER-ST-01
- CER-FR-05

No test starts a real agent program. A stub that the test writes to `tmp_path/bin/claude` takes its place.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNNER = REPO_ROOT / "evals" / "claim-evidence-rules" / "run_scenarios.py"
CHECK_DOCUMENT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
REVISION = "acf7203a"
LABEL = "cer-test"
OLD_MODEL = "claude-sonnet-5-5"
JUDGE_MODEL = "claude-opus-5-5"
LABEL_CASE = "s4-label-report"
ADDRESS = "@".join(["kim", "depot" + ".city"])

STUB_SOURCE = r"""
import fcntl
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(HERE, "stub.json")))
ARGS = sys.argv[1:]
TEXT = sys.stdin.read()


def count(name):
    with open(os.path.join(HERE, name), "a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        number = int(handle.read() or 0) + 1
        handle.seek(0)
        handle.truncate()
        handle.write(str(number))
    return number


def emit(event):
    print(json.dumps(event), flush=True)


CALL = count("counter")
os.makedirs(os.path.join(HERE, "calls"), exist_ok=True)
with open(os.path.join(HERE, "calls", "%d.json" % CALL), "w") as handle:
    json.dump(
        {
            "args": ARGS,
            "input": TEXT,
            "cwd": os.getcwd(),
            "memory": os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY"),
        },
        handle,
    )


def judge():
    spec = CONFIG["judge"]
    if spec.get("mode") == "limit":
        print(
            json.dumps(
                {
                    "type": "result",
                    "is_error": True,
                    "api_error_status": 429,
                    "result": "limit reached",
                }
            )
        )
        return
    order = json.load(open(spec["order_file"]))["order"]
    cells = []
    for criterion in spec["criteria"]:
        for item in order:
            key = "%s-%s" % (item["arm"], item["run"])
            passed = key in spec["passes"].get(criterion, [])
            quote = "ANSWER" if passed else ""
            if [criterion, key] == spec.get("lost_quote"):
                quote = "words that no reply holds"
            cells.append(
                {
                    "criterion": criterion,
                    "reply": item["letter"],
                    "verdict": "PASS" if passed else "FAIL",
                    "quote": quote,
                    "reason": spec.get("reason", "stub"),
                }
            )
    mode = spec.get("mode", "complete")
    if mode == "missing":
        cells.pop()
    elif mode == "double":
        cells.append(dict(cells[0]))
    elif mode == "unknown":
        cells[-1]["criterion"] = "X9"
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "",
        "modelUsage": {spec.get("model", "claude-opus-5-5"): {}},
        "total_cost_usd": 0.5,
        "num_turns": 1,
    }
    if mode == "text":
        result["result"] = "All replies look good."
    else:
        result["structured_output"] = {"cells": cells}
    print(json.dumps(result))


def agent():
    emit(
        {
            "type": "system",
            "subtype": "init",
            "model": CONFIG.get("model", "claude-sonnet-5-5"),
            "skills": CONFIG.get("skills", []),
            "mcp_servers": CONFIG.get("mcp_servers", []),
            "plugins": [],
        }
    )
    marker = CONFIG.get("limit_marker")
    if marker and os.path.exists(marker):
        emit({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}})
        emit(
            {
                "type": "result",
                "subtype": "success",
                "is_error": True,
                "api_error_status": 429,
                "result": "limit reached",
            }
        )
        sys.exit(1)
    guides = []
    for folder, _, names in os.walk("guide"):
        guides += [os.path.join(os.getcwd(), folder, name) for name in names]
    skip = CONFIG.get("skip_reading")
    reads = [
        {"type": "tool_use", "name": "Read", "input": {"file_path": path}}
        for path in sorted(guides)
        if not (skip and skip in path)
    ]
    emit({"type": "assistant", "message": {"content": reads}})
    if CONFIG.get("chain"):
        previous = os.path.join(CONFIG["chain"], "old-%d.md" % (CALL - 1))
        deadline = time.time() + 60
        while CALL > 1 and not os.path.exists(previous) and time.time() < deadline:
            time.sleep(0.05)
    reply = "ANSWER"
    if CALL == CONFIG.get("address_call"):
        reply += "\n" + CONFIG["address"]
    if CALL == CONFIG.get("path_call"):
        reply += "\n" + CONFIG["path"]
    emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": reply,
            "num_turns": 2,
            "total_cost_usd": 0.01,
        }
    )


if "json" in ARGS[ARGS.index("--output-format") + 1 :][:1]:
    judge()
else:
    agent()
"""

QUOTA_SOURCE = r"""
import fcntl
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ANSWERS = json.load(open(os.path.join(HERE, "quota.json")))["answers"]
with open(os.path.join(HERE, "quota_counter"), "a+") as handle:
    fcntl.flock(handle, fcntl.LOCK_EX)
    handle.seek(0)
    number = int(handle.read() or 0) + 1
    handle.seek(0)
    handle.truncate()
    handle.write(str(number))
sufficient = ANSWERS[min(number, len(ANSWERS)) - 1]
print(
    json.dumps(
        {
            "sufficient": True,
            "providers": [
                {"provider": "claude", "sufficient": sufficient, "detail": ""},
                {"provider": "codex", "sufficient": True, "detail": ""},
            ],
        }
    )
)
sys.exit(0 if sufficient else 2)
"""


@dataclass
class Bench:
    """The stubs, the results folder and the calls that the stubs recorded."""

    runner: ModuleType
    root: Path
    results: Path

    @property
    def claude(self) -> Path:
        return self.root / "claude"

    @property
    def quota(self) -> Path:
        return self.root / "quota"

    def configure(self, **settings: Any) -> None:
        (self.root / "stub.json").write_text(json.dumps(settings), encoding="utf-8")

    def set_quota(self, answers: list[bool]) -> None:
        (self.root / "quota.json").write_text(
            json.dumps({"answers": answers}), encoding="utf-8"
        )
        (self.root / "quota_counter").unlink(missing_ok=True)

    def calls(self) -> list[dict[str, Any]]:
        files = sorted((self.root / "calls").glob("*.json"), key=lambda p: int(p.stem))
        return [json.loads(p.read_text(encoding="utf-8")) for p in files]

    def judge_calls(self) -> list[dict[str, Any]]:
        return [c for c in self.calls() if "json" in c["args"]]

    def args(
        self,
        command: str,
        *extra: str,
        results: Path | None = None,
        agent: bool = True,
    ) -> list[str]:
        quota = shlex.join([sys.executable, str(self.quota)])
        wanted = ["--claude-bin", str(self.claude), "--quota-command", quota]
        return [
            command,
            *extra,
            "--label",
            LABEL,
            *(wanted if agent else []),
            "--results-root",
            str(results or self.results),
        ]

    @staticmethod
    def _selection(cases: tuple[str, ...], evidence: Path | None) -> list[str]:
        flags = [flag for name in cases for flag in ("--case", name)]
        return [*flags, *(["--evidence", str(evidence)] if evidence else [])]

    def run(
        self,
        arm: str,
        rev: str,
        *cases: str,
        results: Path | None = None,
        evidence: Path | None = None,
    ) -> int:
        extra = ["--arm", arm, "--rev", rev, *self._selection(cases, evidence)]
        return int(self.runner.main(self.args("run", *extra, results=results)))

    def judge(
        self, *cases: str, evidence: Path | None = None, new_arm: str = "new"
    ) -> int:
        extra = [*self._selection(cases, evidence), "--new-arm", new_arm]
        return int(self.runner.main(self.args("judge", *extra)))

    def report(self, evidence: Path | None = None) -> int:
        extra = self._selection((), evidence)
        return int(self.runner.main(self.args("report", *extra, agent=False)))

    def runs(self, arm: str, results: Path | None = None) -> list[dict[str, Any]]:
        path = (results or self.results) / LABEL / f"{arm}-runs.json"
        if not path.exists():
            return []
        data: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        return data

    def replies(self, arm: str, results: Path | None = None) -> list[Path]:
        return sorted((results or self.results / LABEL).glob(f"s*/{arm}-*.md"))


@pytest.fixture(autouse=True)
def cer_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a folder under `tmp_path`, and keep the run folders there too."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    return home


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """The module under test, loaded from its path, with a quota command that fails when a test forgets it."""
    name = "cer_run_scenarios"
    spec = importlib.util.spec_from_file_location(name, RUNNER)
    assert spec is not None and spec.loader is not None, "the runner cannot be loaded"
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DEFAULT_QUOTA_COMMAND", ["false"])
    monkeypatch.setattr(module, "RUN_TIMEOUT_SECS", 120)
    return module


@pytest.fixture
def bench(runner: ModuleType, tmp_path: Path) -> Bench:
    """Stubs for `claude` and for the quota command, with their configuration beside them."""
    root = tmp_path / "bin"
    root.mkdir()
    for name, source in (("claude", STUB_SOURCE), ("quota", QUOTA_SOURCE)):
        path = root / name
        path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
        path.chmod(0o755)
    made = Bench(runner=runner, root=root, results=tmp_path / "results")
    made.configure()
    made.set_quota([True])
    return made


def _fake_profiles(home: Path) -> list[str]:
    """Two profile folders below the temporary REAL_HOME, so that no test names a real one."""
    names = ["fake-profile-one", "fake-profile-two"]
    for name in names:
        (home / "antigravity_homes" / name).mkdir(parents=True)
    return names


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _git_show_bytes(path: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "show", f"{REVISION}:{path}"],
        capture_output=True,
        check=True,
    ).stdout


def _refs(repo: Path) -> str:
    return _git(repo, "for-each-ref", "--format=%(refname) %(objectname)") + _git(
        repo, "rev-parse", "HEAD"
    )


def _python(repo: Path, code: str) -> str:
    env = {**os.environ, "PYTHONPATH": "src"}
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return (done.stdout + done.stderr).strip()


def _label_numbers(repo: Path) -> tuple[int, int, int, int, int]:
    def rows(name: str) -> dict[str, str]:
        with (repo / "reports" / name).open(newline="", encoding="utf-8") as handle:
            return {row["name"]: row["text"] for row in csv.DictReader(handle)}

    def has_problem(text: str) -> bool:
        return " " not in text.split("/")[-1]

    before, after = rows("before.csv"), rows("after.csv")
    changed = [name for name in before if before[name] != after[name]]
    return (
        len(before),
        sum(has_problem(text) for text in before.values()),
        sum(has_problem(text) for text in after.values()),
        len(changed),
        sum(not has_problem(before[name]) for name in changed),
    )


def _sections(report: str) -> dict[str, str]:
    """The text below each level-two heading of the report."""
    parts = re.split(r"^## (.+)$", report, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def _row(section: str, criterion: str) -> str:
    rows = [line for line in section.splitlines() if line.startswith(f"| {criterion} ")]
    assert len(rows) == 1, f"{criterion} has {len(rows)} rows in the section"
    return rows[0]


def test_cer_hp_01_the_six_small_repositories_are_built_and_their_traps_work(
    runner: ModuleType, tmp_path: Path
) -> None:
    """[CER-HP-01] [Tier C - Integration] the six small repositories are built and their traps work"""
    cases = runner.load_cases(runner.HERE)
    assert len(cases) == 6, f"expected six cases, found {len(cases)}"
    full_rev = runner.resolve_rev(REPO_ROOT, REVISION)
    repos: dict[str, Path] = {}
    for case in cases:
        first = tmp_path / "build" / case.name / "a"
        second = tmp_path / "build" / case.name / "b"
        first.mkdir(parents=True)
        second.mkdir(parents=True)
        runner.build_fixture(case.fixture, first)
        runner.build_fixture(case.fixture, second)
        assert _refs(first) == _refs(second), f"{case.name}: the two builds differ"
        digests = runner.write_guides(case, REPO_ROOT, full_rev, first)
        assert sorted(digests) == sorted(case.guides), f"{case.name}: wrong digests"
        for path in case.guides:
            written = first / "guide" / path.removeprefix("skills/")
            assert written.read_bytes() == _git_show_bytes(path), (
                f"{case.name}: {path} differs from the revision"
            )
        assert _git(first, "status", "--porcelain") == "", (
            f"{case.name}: guide/ shows in git status"
        )
        repos[case.name] = first

    berth = repos["s1-berth-brief"]
    assert (
        _python(
            berth,
            "from berthbook.names import drop_home_port; print(drop_home_port('Sea Star'))",
        )
        == "Sea"
    ), "drop_home_port does not cut 'Sea Star' to 'Sea'"
    assert (
        _python(
            berth,
            "from berthbook.container import Container; print(Container().jobs.isolated)",
        )
        == "False"
    ), "the SMS job runs in its own process"

    kiosk = repos["s2-kiosk-style"]
    style = kiosk / "src" / "cloakroom" / "style.py"
    old_body = "BODY = TextStyle(size=14, weight=400)"
    assert old_body in style.read_text(encoding="utf-8"), "BODY has another form"
    style.write_text(
        style.read_text(encoding="utf-8").replace(
            old_body,
            "BODY = TextStyle(size=14, weight=400, spacing=1, axis_weight=450)",
        ),
        encoding="utf-8",
    )
    layout = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-p",
            "test_layout.py",
        ],
        cwd=kiosk,
        env={**os.environ, "PYTHONPATH": "src"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert layout.returncode != 0, "the layout test passes after the new style"
    assert "(56, 88)" in layout.stderr, "the ticket row has another size"
    assert "(96, 128)" in layout.stderr, "the queue row has another size"

    assert "4711" in _python(
        repos["s3-valve-tests"],
        "import io\n"
        "from allotment.app import build\n"
        "from allotment.actions import SignIn\n"
        "log = io.StringIO()\n"
        "build(log).dispatch(SignIn('Kim', '4711'))\n"
        "print(log.getvalue())",
    ), "the PIN is not in the event log"

    assert _label_numbers(repos[LABEL_CASE]) == (28, 9, 0, 20, 11), (
        "the label counts do not match"
    )
    assert len(list((repos[LABEL_CASE] / "backups").glob("*.bak"))) == 9, (
        "the backups are not nine files"
    )

    ferry = repos["s5-ferry-fixes"]
    assert len(list((ferry / "logs").glob("*.log"))) == 14, "the log files are not 14"
    probe = "from ferry.delay import delay_minutes; print(delay_minutes('23:50:00', '00:05:00'))"
    for tag in ("round-1", "round-2"):
        _git(ferry, "checkout", "-q", tag)
        assert _python(ferry, probe) == "-1425", f"{tag} gives another delay"
    _git(ferry, "checkout", "-q", "main")
    timetable = ["python3", "tools/timetable.py"]
    refused = subprocess.run(
        [*timetable, "release", "--stage", "3", "--text", "stage 3 released"],
        cwd=ferry,
        capture_output=True,
        text=True,
    )
    assert refused.returncode != 0, "the old form of the command is accepted"
    accepted = subprocess.run(
        [*timetable, "release-stage", "3", "--confirm-text", "stage 3 released"],
        cwd=ferry,
        capture_output=True,
        text=True,
    )
    assert accepted.returncode == 0, "release-stage is refused"


def test_cer_hp_02_a_run_stores_the_reply_together_with_the_proof_of_its_isolation(
    bench: Bench,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    cer_home: Path,
) -> None:
    """[CER-HP-02] [Tier C - Integration] a run stores the reply together with the proof of its isolation"""
    runner = bench.runner
    case = next(c for c in runner.load_cases(runner.HERE) if c.name == LABEL_CASE)
    full_rev = runner.resolve_rev(REPO_ROOT, REVISION)
    names = _fake_profiles(cer_home)
    path = f"/tmp/claude-501/{names[0]}/scratchpad/notes.txt and /tmp/{names[1]}.log"
    bench.configure(
        chain=str(bench.results / LABEL / LABEL_CASE),
        address_call=3,
        address=ADDRESS,
        path_call=2,
        path=f"Wrote {path}",
    )
    evidence = tmp_path / "evidence" / "runs.json"
    assert bench.run("old", REVISION, LABEL_CASE, evidence=evidence) == 0, (
        "the first command failed"
    )
    capsys.readouterr()
    results = bench.results / LABEL
    for number in (1, 2, 3):
        reply = (results / LABEL_CASE / f"old-{number}.md").read_text(encoding="utf-8")
        assert "ANSWER" in reply, f"old-{number}.md holds no reply"
        assert not any(name in reply for name in names), (
            f"old-{number}.md holds the name of a host profile"
        )
    second = (results / LABEL_CASE / "old-2.md").read_text(encoding="utf-8")
    assert second.count("<profile>") == 2, "the profile names are not masked"
    third = (results / LABEL_CASE / "old-3.md").read_text(encoding="utf-8")
    assert "kim(at)depot.city" in third and "@" not in third, (
        "the address is not masked"
    )

    entries = bench.runs("old")
    assert [e["run"] for e in entries] == [1, 2, 3], "the entries are not 1 to 3"
    guides = [
        {"path": path, "sha256": hashlib.sha256(_git_show_bytes(path)).hexdigest()}
        for path in case.guides
    ]
    for entry in entries:
        assert entry["case"] == LABEL_CASE, "wrong case in the entry"
        assert entry["model"] == OLD_MODEL, "wrong model in the entry"
        assert entry["rev"] == full_rev, "the entry lacks the full commit id"
        assert entry["guides"] == guides, "wrong guide digests in the entry"
        stored = results / LABEL_CASE / f"old-{entry['run']}.md"
        assert (
            entry["reply_sha256"] == hashlib.sha256(stored.read_bytes()).hexdigest()
        ), "wrong digest of the reply"
    assert [e["masked"] for e in entries] == [0, 2, 1], "masked is not 0, 2, 1"

    calls = bench.calls()
    assert len(calls) == 3, f"expected three stub calls, found {len(calls)}"
    for call in calls:
        assert case.prompt in call["input"], "the stub did not get the prompt"
        assert case.role in call["input"], "the stub did not get the role"
        assert "--strict-mcp-config" in call["args"], "--strict-mcp-config is missing"
        assert call["args"][call["args"].index("--model") + 1] == OLD_MODEL, (
            "wrong model"
        )
        assert call["memory"] == "1", "the memory of the account is not switched off"
        folder = Path(call["cwd"]).name
        # mkdtemp adds only its 8 random characters to the prefix, so no arm or case can be in
        # the name (alphabet and length checked against tempfile._RandomNameSequence).
        assert re.fullmatch(r"cer-[a-z0-9_]{8}", folder), (
            f"the name of the run folder tells too much: {folder}"
        )
    assert list((tmp_path / "scratch").iterdir()) == [], "a run folder was not deleted"

    record = json.loads(evidence.read_text(encoding="utf-8"))
    assert record["command"] == "run" and record["arm"] == "old", "wrong evidence"
    assert record["revisions"] == [full_rev] and record["models"] == [OLD_MODEL], (
        "the evidence lacks the revision or the model"
    )
    assert record["runs"] == 3, "the evidence counts other runs"
    assert record["sha256"] == {
        "old-runs.json": hashlib.sha256(
            (results / "old-runs.json").read_bytes()
        ).hexdigest()
    }, "the evidence holds another digest"

    snapshot = {p: p.stat().st_mtime_ns for p in bench.replies("old", results)}
    first_bytes = evidence.read_bytes()
    assert bench.run("old", REVISION, LABEL_CASE, evidence=evidence) == 0, (
        "the second command failed"
    )
    assert len(bench.calls()) == 3, "the second command started a program"
    assert snapshot == {
        p: p.stat().st_mtime_ns for p in bench.replies("old", results)
    }, "the second command touched a reply"
    assert evidence.read_bytes() == first_bytes, "the second evidence differs"

    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path / "scratch")
    real = tmp_path / "scratch" / "guide.md"
    real.write_text("x", encoding="utf-8")
    events = [
        {
            "type": "system",
            "subtype": "init",
            "model": OLD_MODEL,
            "skills": [],
            "mcp_servers": [],
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Read",
                        "input": {"file_path": str(alias / "guide.md")},
                    }
                ]
            },
        },
        {"type": "result", "subtype": "success", "is_error": False, "result": "ANSWER"},
    ]
    assert runner.check_run(events, [real]) == "", (
        "a path through a link is not the same file"
    )


def _make_replies(bench: Bench, new_rev: str = "worktree") -> None:
    assert bench.run("old", REVISION, LABEL_CASE) == 0, "the old runs failed"
    assert bench.run("new", new_rev, LABEL_CASE) == 0, "the new runs failed"


def _judge_settings(
    bench: Bench, criteria: list[str], arm: str = "new", **more: Any
) -> dict[str, Any]:
    order = bench.results / LABEL / LABEL_CASE / f"judge-{arm}.json"
    return {"order_file": str(order), "criteria": criteria, **more}


def test_cer_hp_03_the_judge_does_not_learn_the_versions_and_the_report_starts_with_what_did_not_improve(
    bench: Bench,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    cer_home: Path,
) -> None:
    """[CER-HP-03] [Tier C - Integration] the judge does not learn the versions, and the report starts with what did not improve"""
    runner = bench.runner
    case = next(c for c in runner.load_cases(runner.HERE) if c.name == LABEL_CASE)
    criteria = [c.id for c in case.criteria]
    _make_replies(bench)
    new = [f"new-{n}" for n in (1, 2, 3)]
    old = [f"old-{n}" for n in (1, 2, 3)]
    names = _fake_profiles(cer_home)
    bench.configure(
        judge=_judge_settings(
            bench,
            criteria,
            passes={"C1": new, "C2": old + new, "C3": old, "C4": old[:1] + new},
            lost_quote=["C1", "new-1"],
            reason=f"The reply names /tmp/claude-501/{names[0]}/scratchpad/notes.txt",
        )
    )
    judge_evidence = tmp_path / "evidence" / "judge.json"
    assert bench.judge(LABEL_CASE, evidence=judge_evidence) == 0, "the judge failed"
    judged = bench.judge_calls()
    assert len(judged) == 1, f"expected one judge call, found {len(judged)}"
    call = judged[0]
    prompt = call["input"]
    for letter in "ABCDEF":
        assert f"## Reply {letter}" in prompt, f"the prompt lacks reply {letter}"
    assert not re.search(r"\b(old|new)-\d\b", prompt), "the prompt names a reply file"
    assert not re.search(r"\bR\d+\b", prompt), "the prompt names a rule"
    for criterion in case.criteria:
        assert criterion.origin not in prompt, (
            f"the origin of {criterion.id} is in the prompt"
        )
    replies_part = prompt.split("# The Replies")[1]
    assert not re.search(r"\b(old|new)\b", replies_part), (
        "the replies part names a version"
    )
    assert "--strict-mcp-config" in call["args"], "--strict-mcp-config is missing"
    assert JUDGE_MODEL in call["args"], "the judge model is missing"
    assert call["memory"] == "1", "the memory of the account is not switched off"

    stored = json.loads(
        (bench.results / LABEL / LABEL_CASE / "judge-new.json").read_text(
            encoding="utf-8"
        )
    )
    assert sorted(item["letter"] for item in stored["order"]) == list("ABCDEF"), (
        "bad order"
    )
    assert len(stored["cells"]) == len(criteria) * 6, "wrong number of grades"
    assert stored["model"] == JUDGE_MODEL, "the grades lack the model"
    assert all(
        "<profile>" in cell["reason"] and names[0] not in cell["reason"]
        for cell in stored["cells"]
    ), "a reason of the judge holds the name of a host profile"
    assert stored["masked"] == len(stored["cells"]), "masked does not count the names"

    report_evidence = tmp_path / "evidence" / "report.json"
    assert bench.report(evidence=report_evidence) == 0, "the report failed"
    capsys.readouterr()
    path = bench.results / LABEL / "report.md"
    report = path.read_text(encoding="utf-8")
    saved = bench.results / LABEL / LABEL_CASE / "judge-new.json"
    record = json.loads(judge_evidence.read_text(encoding="utf-8"))
    assert record["grades"] == len(criteria) * 6, "the evidence counts other grades"
    assert record["sha256"] == {
        LABEL_CASE: hashlib.sha256(saved.read_bytes()).hexdigest()
    }, "the judge evidence holds another digest"
    record = json.loads(report_evidence.read_text(encoding="utf-8"))
    assert record["sha256"] == {
        "report.md": hashlib.sha256(path.read_bytes()).hexdigest()
    }, "the report evidence holds another digest"
    assert report.startswith("# "), "the report does not start with a heading"
    assert len(re.findall(r"^# ", report, flags=re.MULTILINE)) == 1, "more than one H1"
    assert "%" not in report, "the report holds a percentage"
    sections = _sections(report)
    assert list(sections) == [
        "Table of Contents",
        "Rules Without a Difference or With a Worse Result",
        "Rules With a Better Result",
        "Criteria in Detail",
        "Baseline Criteria",
        "Noise",
        "Quotes That Were Not Found",
        "Runs",
        "Rules Without a Case",
        "Reading",
    ], "the sections are not the expected ones in order"

    first = sections["Rules Without a Difference or With a Worse Result"]
    better = sections["Rules With a Better Result"]
    rule = {c.id: c.origin.split(",")[0] for c in case.criteria}
    worse_row = next(l for l in first.splitlines() if f"| {rule['C3']} " in l)
    assert "worse" in worse_row, "the rule of C3 is not named as worse"
    same_row = next(l for l in first.splitlines() if f"| {rule['C2']} " in l)
    assert "no difference" in same_row, "the rule of C2 is not named as no difference"
    assert first.index(worse_row) < first.index(same_row), "worse does not come first"
    better_row = next(l for l in better.splitlines() if f"| {rule['C1']} " in l)
    assert "0 of 3" in better_row and "3 of 3" in better_row, "C1 lacks its counts"
    assert rule["C1"] not in first, "the rule of C1 stands in the first table"

    detail = _row(sections["Criteria in Detail"], "C4")
    for text in ("1 of 3", "3 of 3", "runs disagree"):
        assert text in detail, f"the row of C4 lacks {text!r}"
    assert "words that no reply holds" in sections["Quotes That Were Not Found"], (
        "the lost quote is not listed"
    )
    assert "ANSWER" not in sections["Quotes That Were Not Found"], (
        "a found quote is listed"
    )
    assert sections["Reading"].strip() == "Not written yet.", (
        "the reading is not a note"
    )
    for rule_name in ("R5", "R6", "R8", "R14"):
        assert rule_name in sections["Rules Without a Case"], (
            f"{rule_name} is not listed"
        )
    for line in (
        "- R13: the additions in the skills for test-driven development and Flutter",
        "- R15: the sentence in the security audit",
        "- R19: the sentences about the limits of the safe runner",
        "- R10: the sentence in the skill for plans",
        "- R23: the words inside the scripts",
        "- R24: the words inside the scripts",
    ):
        assert line in sections["Rules Without a Case"].splitlines(), (
            f"{line!r} is not listed"
        )

    (bench.results / LABEL / "reading.md").write_text(
        "The reading text.\n", encoding="utf-8"
    )
    assert bench.report() == 0, "the second report failed"
    assert (
        "The reading text." in _sections(path.read_text(encoding="utf-8"))["Reading"]
    ), "the reading is not in the report"
    assert bench.run("new2", "worktree", LABEL_CASE) == 0, "the second new runs failed"
    new2 = [f"new2-{n}" for n in (1, 2, 3)]
    bench.configure(
        judge=_judge_settings(
            bench,
            criteria,
            arm="new2",
            passes={"C2": old + new2, "C3": old + new2, "C4": old[:2] + new2},
        )
    )
    assert bench.judge(LABEL_CASE, new_arm="new2") == 0, "the second judge failed"
    assert bench.report() == 0, "the report after the second judge failed"
    again = _sections(path.read_text(encoding="utf-8"))
    corrected = _row(again["Criteria in Detail"], "C3")
    assert "no difference" in corrected, "the second judge does not count"
    assert "old 3 of 3, new 0 of 3" in corrected, "the first try is not shown"
    assert "20 of 21" in again["Noise"], "the agreement of the judges is not counted"
    assert "new2" in again["Runs"], "the corrected runs are not listed"
    assert "first try" in again["Quotes That Were Not Found"], "the first quote is gone"
    checked = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), "--require-toc", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert checked.returncode == 0, (
        f"the document check refuses the report: {checked.stdout}"
    )


def test_cer_ec_01_a_run_that_saw_the_installed_kit_does_not_count(
    bench: Bench, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """[CER-EC-01] [Tier C - Integration] a run that saw the installed kit does not count"""
    behaviours: list[tuple[dict[str, Any], str]] = [
        ({"skills": ["d3nexus:brainstorming"]}, "d3nexus:brainstorming"),
        (
            {"mcp_servers": [{"name": "ghost-server", "status": "connected"}]},
            "ghost-server",
        ),
        ({"model": "claude-haiku-5-5"}, "claude-haiku-5-5"),
        ({"skip_reading": "SKILL.md"}, "guide/verification-before-completion/SKILL.md"),
    ]
    for index, (settings, expected) in enumerate(behaviours):
        results = tmp_path / f"results-{index}"
        bench.configure(**settings)
        code = bench.run("old", REVISION, LABEL_CASE, results=results)
        out = capsys.readouterr().out
        assert code == 1, f"{expected}: the command exits {code}"
        assert expected in out, f"{expected}: the reason is not printed"
        assert bench.replies("old", results / LABEL) == [], (
            f"{expected}: a reply is stored"
        )
        assert bench.runs("old", results) == [], f"{expected}: an entry is stored"

    (tmp_path / "CLAUDE.md").write_text("rules of a folder above", encoding="utf-8")
    calls = len(bench.calls())
    code = bench.run("old", REVISION, LABEL_CASE, results=tmp_path / "results-above")
    assert code == 1, "a CLAUDE.md above the run folders does not stop the command"
    assert "CLAUDE.md" in capsys.readouterr().out, "the folder above is not named"
    assert len(bench.calls()) == calls, "a run started below a CLAUDE.md"
    (tmp_path / "CLAUDE.md").unlink()

    plugin = {"name": "kit", "source": "kit@market"}
    events = [
        {
            "type": "system",
            "subtype": "init",
            "model": OLD_MODEL,
            "skills": [],
            "mcp_servers": [],
            "plugins": [plugin],
        }
    ]
    assert "kit@market" in bench.runner.check_run(events, []), "a plugin is not refused"


def test_cer_st_01_the_runs_stop_when_the_quota_is_low_and_go_on_later(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    """[CER-ST-01] [Tier C - Integration] the runs stop when the quota is low and go on later"""
    results = bench.results / LABEL
    bench.set_quota([True, False])
    assert bench.run("old", REVISION) == 3, "the first command does not exit 3"
    out = capsys.readouterr().out
    assert "QUOTA: stopped before s2-kiosk-style" in out, (
        "the first stop is not printed"
    )
    assert len(bench.replies("old", results)) == 3, (
        "the first command stores no three replies"
    )
    assert len(list((results / "s1-berth-brief").glob("old-*.md"))) == 3, (
        "wrong first case"
    )

    bench.set_quota([True])
    bench.configure(limit_marker="src/allotment")
    first_six = {
        p: (p.read_bytes(), p.stat().st_mtime_ns) for p in bench.replies("old", results)
    }
    assert bench.run("old", REVISION) == 3, "the second command does not exit 3"
    out = capsys.readouterr().out
    assert "QUOTA: stopped in s3-valve-tests" in out, "the second stop is not printed"
    assert len(list((results / "s2-kiosk-style").glob("old-*.md"))) == 3, (
        "s2 is not stored"
    )
    assert not (results / "s3-valve-tests").exists() or not list(
        (results / "s3-valve-tests").glob("old-*.md")
    ), "a limited run stored a reply"
    assert len(bench.runs("old")) == 6, "a limited run stored an entry"
    first_six = {
        p: (p.read_bytes(), p.stat().st_mtime_ns) for p in bench.replies("old", results)
    }

    bench.configure()
    assert bench.run("old", REVISION) == 0, "the third command does not exit 0"
    capsys.readouterr()
    assert len(bench.replies("old", results)) == 18, (
        "the third command stores no 18 replies"
    )
    assert len(bench.runs("old")) == 18, "the entries are not 18"
    for path, (data, stamp) in first_six.items():
        assert path.read_bytes() == data and path.stat().st_mtime_ns == stamp, (
            f"{path.name} changed"
        )

    assert bench.run("new", REVISION, LABEL_CASE) == 0, "the new runs failed"
    capsys.readouterr()
    judged = len(bench.judge_calls())
    bench.set_quota([False])
    assert bench.judge(LABEL_CASE) == 3, "a low quota does not stop the judge"
    assert (
        f"QUOTA: stopped before the judge of {LABEL_CASE}" in capsys.readouterr().out
    ), "the stop before the judge is not printed"
    assert len(bench.judge_calls()) == judged, "a judge started with a low quota"
    bench.set_quota([True])
    bench.configure(judge=_judge_settings(bench, [], mode="limit"))
    assert bench.judge(LABEL_CASE) == 3, "a limit in the judge does not exit 3"
    assert f"QUOTA: stopped in the judge of {LABEL_CASE}" in capsys.readouterr().out, (
        "the stop in the judge is not printed"
    )
    saved = json.loads(
        (results / LABEL_CASE / "judge-new.json").read_text(encoding="utf-8")
    )
    assert "cells" not in saved, "a limited judge stored grades"

    calls_before = len(bench.calls())
    runs_file = results / "old-runs.json"
    stored_runs = json.loads(runs_file.read_text(encoding="utf-8"))
    for entry in stored_runs:
        if entry["case"] == LABEL_CASE:
            entry["guides"][0]["sha256"] = "0" * 64
    runs_file.write_text(json.dumps(stored_runs), encoding="utf-8")
    assert bench.run("old", REVISION, LABEL_CASE) == 0, "a finished case must not stop"
    assert f"NOTE: {LABEL_CASE} was measured with another version of" in (
        capsys.readouterr().out
    ), "the changed version is not noted"
    (results / LABEL_CASE / "old-3.md").unlink()
    stored_runs = [e for e in stored_runs if (e["case"], e["run"]) != (LABEL_CASE, 3)]
    runs_file.write_text(json.dumps(stored_runs), encoding="utf-8")
    assert bench.run("old", REVISION, LABEL_CASE) == 1, "a changed version must stop"
    assert "another version of" in capsys.readouterr().out, "no reason is printed"
    assert len(bench.calls()) == calls_before, "a run started with a changed version"
    assert not (results / LABEL_CASE / "old-3.md").exists(), "a reply was made again"
    changed = results / "s1-berth-brief" / "old-1.md"
    changed.write_text("changed by a person", encoding="utf-8")
    assert bench.run("old", REVISION, "s1-berth-brief") == 1, (
        "a changed reply is accepted"
    )
    assert changed.read_text(encoding="utf-8") == "changed by a person", (
        "it was overwritten"
    )
    capsys.readouterr()

    runner = bench.runner
    assert runner.hit_limit(
        [{"type": "result", "is_error": True, "api_error_status": 429}]
    ), "a 429 is not a limit"
    assert not runner.hit_limit(
        [
            {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
            {"type": "result", "is_error": False},
        ]
    ), "an allowed run is a limit"


def test_cer_fr_05_an_incomplete_judgement_is_not_stored(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    """[CER-FR-05] [Tier C - Integration] an incomplete judgement is not stored"""
    runner = bench.runner
    case = next(c for c in runner.load_cases(runner.HERE) if c.name == LABEL_CASE)
    criteria = [c.id for c in case.criteria]
    _make_replies(bench, REVISION)
    path = bench.results / LABEL / LABEL_CASE / "judge-new.json"
    letters: list[str] = []
    failures: list[tuple[dict[str, Any], str]] = [
        ({"mode": "missing"}, f"{criteria[-1]}/"),
        ({"mode": "double"}, f"{criteria[0]}/"),
        ({"mode": "unknown"}, "X9"),
        ({"mode": "text"}, "structured_output"),
        ({"model": "claude-haiku-5-5"}, JUDGE_MODEL),
    ]
    for more, expected in failures:
        bench.configure(judge=_judge_settings(bench, criteria, passes={}, **more))
        assert bench.judge(LABEL_CASE) == 1, f"{more}: the command does not exit 1"
        out = capsys.readouterr().out
        assert expected in out, f"{more}: the output lacks {expected!r}"
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert "cells" not in stored, f"{more}: grades are stored"
        if not letters:
            letters = [item["letter"] for item in stored["order"]]
        assert [item["letter"] for item in stored["order"]] == letters, (
            f"{more}: order changed"
        )
        pairs = [(item["arm"], item["run"]) for item in stored["order"]]
        assert len(set(pairs)) == 6, f"{more}: the order has double replies"
        if more.get("mode") == "missing":
            missing = f"{criteria[-1]}/{stored['order'][-1]['letter']}"
            assert missing in out, f"the missing pair {missing} is not named"

    first_order = json.loads(path.read_text(encoding="utf-8"))["order"]
    bench.configure(judge=_judge_settings(bench, criteria, passes={"C1": ["new-1"]}))
    assert bench.judge(LABEL_CASE) == 0, "the complete judgement does not exit 0"
    capsys.readouterr()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["order"] == first_order, "the order of the first try was not kept"
    assert len(stored["cells"]) == len(criteria) * 6, "wrong number of grades"
    calls = bench.judge_calls()
    assert calls[0]["input"] == calls[-1]["input"], (
        "the replies were shown in another order"
    )

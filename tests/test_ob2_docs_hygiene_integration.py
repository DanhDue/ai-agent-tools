"""Integration tests for Task 05: the Batch 2 documentation and skill hygiene edits.

Covers BDD Scenarios:
- OB2-HP-01: the consolidated lesson reference and the Group A skills carry every rule
- OB2-HP-02: every pointer to the lesson reference has the right depth and resolves
- OB2-EC-01: the stale commit-format links point at the real heading
- OB2-ST-01: packaging, worktree exit and base-merge texts follow the real transitions
- OB2-AR-01: the edited texts stay inside their caps and name the portable commands
- OB2-FR-01: the recovery rules for blocked tasks, partial re-audits and new rules stand

The tests read English texts under `skills/` and `rules/`, each named here. No `.vi.md` file is opened.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import NamedTuple

KIT = Path(__file__).resolve().parents[1]

LESSONS = "skills/dev-implementation/references/ui-and-test-lessons.md"
WORKER_RULES = "skills/dev-implementation/references/worker-execution-rules.md"
GROUNDING = "skills/dev-brainstorming/references/grounding-and-self-review.md"
REGISTRY = "skills/quality_check/references/provider-registry-contract.md"
CRITICAL_RULES = "rules/CRITICAL_RULES.md"
TTO_TEST = "tests/test_tto_docs_and_slimming.py"

LIFECYCLE = "skills/dev-lifecycle/SKILL.md"
IMPLEMENTATION = "skills/dev-implementation/SKILL.md"
DESIGNER = "skills/dev-designer/SKILL.md"
BRAINSTORMING = "skills/dev-brainstorming/SKILL.md"
DOC_BRAINSTORMING = "skills/doc-brainstorming/SKILL.md"
PRINCIPAL = "skills/principal-review/SKILL.md"
WORKTREES = "skills/using-git-worktrees/SKILL.md"
FINISHING = "skills/finishing-a-development-branch/SKILL.md"
SAVE_CONTEXT = "skills/save-context/SKILL.md"
CHECK_TASKS = "skills/check-tasks/SKILL.md"
QUALITY = "skills/quality_check/SKILL.md"
FLUTTER_QUALITY = "skills/flutter-quality-check/SKILL.md"
DOC_QUALITY = "skills/doc_quality_check/SKILL.md"
VERIFICATION = "skills/verification-before-completion/SKILL.md"
SYNC_CONTRACTS = "skills/sync-shared-contracts/SKILL.md"

LESSON_IDS = {
    "Inline DOM Split Line-Wrap Probe": "2448",
    "Optional Native Library in Device Builds": "2556",
    "Manual Steps Mutating Tracked Files": "2562",
    "Flutter Widget Cleanup Hangs": "2572",
    "Restyling Existing Dialogs and Real-Font Widths": "2597",
    "Frame-Time Acceptance on Slowest Device": "2600",
    "Modal Sheets and System Navigation Bars": "2602",
    "Fake Server Wire-Value Rejection": "2605",
    "Client-Disabled Actions in Mockups": "2608",
    "Stored-Value Write Guards and Readers": "2627",
}
# Where each lesson link must point, as the text of the link target up to the anchor.
POINTER_TARGETS = {
    IMPLEMENTATION: "references/ui-and-test-lessons.md",
    GROUNDING: "../../dev-implementation/references/ui-and-test-lessons.md",
    **{
        path: "../dev-implementation/references/ui-and-test-lessons.md"
        for path in (
            WORKTREES,
            PRINCIPAL,
            "skills/flutter-ui-audit/SKILL.md",
            "skills/test-driven-development/SKILL.md",
            "skills/systematic-debugging/SKILL.md",
            DESIGNER,
            "skills/writing-plans/SKILL.md",
            VERIFICATION,
            SYNC_CONTRACTS,
        )
    },
}
WORD_CAPS = {LIFECYCLE: 2500, IMPLEMENTATION: 4470}
BYTE_CAPS = {DESIGNER: 22528, CRITICAL_RULES: 8192}
COMMIT_ANCHOR = "#2-commit-message-format-universal-standard"
COMMIT_LINK = "../../rules/CRITICAL_RULES.md" + COMMIT_ANCHOR
BARE_COMMANDS = ("python3 scripts/resume_context.py", "python3 scripts/dev_config.py")

HEADING = re.compile(r"(?P<marks>#{1,6})\s+(?P<title>.*?)\s*$")
FENCE = re.compile(r"\s*(```|~~~)")
LESSON_LINK = re.compile(
    r"\]\((?P<path>[^)#\s]*ui-and-test-lessons\.md)(?P<anchor>#[^)\s]*)?\)"
)
REGISTRY_LINK = re.compile(r"provider-registry-contract\.md(?P<anchor>#[^)\s]+)")
TOC_LINK = re.compile(r"\]\((?P<anchor>#[^)\s]+)\)")


class Rule(NamedTuple):
    """One mandated text: the observation it answers, the file, the words that stand in it."""

    obs: str
    path: str
    present: tuple[str, ...]
    absent: tuple[str, ...] = ()


def _read(path: str) -> str:
    return (KIT / path).read_text(encoding="utf-8")


def _squash(text: str) -> str:
    """One line with single spaces, so a rewrapped paragraph still holds its words."""
    return " ".join(text.split())


def _anchor(title: str) -> str:
    """The slug rule of `scripts/verify.sh` section 4."""
    return "#" + re.sub(r"[^\w\s-]", "", title.lower()).replace(" ", "-")


def _headings(text: str) -> list[tuple[str, str]]:
    """Level-2 to level-6 headings outside code fences, as (marks, title)."""
    found: list[tuple[str, str]] = []
    fenced = False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        match = HEADING.fullmatch(line)
        if not fenced and match and len(match["marks"]) >= 2:
            found.append((match["marks"], match["title"]))
    return found


def _section(path: str, title: str) -> list[str] | None:
    """The lines under exactly one heading `title`, up to the next heading of the same or higher rank."""
    lines = _read(path).splitlines()
    starts = [
        (n, len(m["marks"]))
        for n, line in enumerate(lines)
        if (m := HEADING.fullmatch(line)) and m["title"] == title
    ]
    if len(starts) != 1:
        return None
    start, rank = starts[0]
    body: list[str] = []
    for line in lines[start + 1 :]:
        match = HEADING.fullmatch(line)
        if match and len(match["marks"]) <= rank:
            break
        body.append(line)
    return body


def _rule_problems(rules: tuple[Rule, ...]) -> list[str]:
    problems: list[str] = []
    for rule in rules:
        text = _squash(_read(rule.path))
        where = f"{rule.path} ({rule.obs})"
        problems.extend(
            f"{where}: missing {word!r}" for word in rule.present if word not in text
        )
        problems.extend(
            f"{where}: still holds {word!r}" for word in rule.absent if word in text
        )
    return problems


def _lesson_problems() -> list[str]:
    """The reference holds a linked ToC over its ten lessons, and each lesson names its observation."""
    text = _read(LESSONS)
    titles = [title for marks, title in _headings(text) if marks == "##"]
    toc = _section(LESSONS, "Table of Contents") or []
    toc_anchors = [m["anchor"] for line in toc for m in TOC_LINK.finditer(line)]
    lessons = [title for title in titles if title != "Table of Contents"]
    problems: list[str] = []
    if lessons != list(LESSON_IDS):
        problems.append(
            f"{LESSONS}: lesson sections are {lessons}, not {list(LESSON_IDS)}"
        )
    problems.extend(
        f"{LESSONS}: the ToC has no working link to '{title}'"
        for title in LESSON_IDS
        if toc_anchors.count(_anchor(title)) != 1
    )
    problems.extend(
        f"{LESSONS}: the ToC links {anchor}, which is no heading"
        for anchor in toc_anchors
        if anchor not in {_anchor(title) for title in titles}
    )
    for title, obs in LESSON_IDS.items():
        body = _squash(" ".join(_section(LESSONS, title) or []))
        if f"Observation `{obs}`" not in body:
            problems.append(f"{LESSONS}: '{title}' does not name observation {obs}")
    return problems


GROUP_A = (
    Rule("2476", WORKER_RULES, ("base moved during run", "quiet")),
    Rule("2476", QUALITY, ("base moved during run",)),
    Rule("2476", VERIFICATION, ("quiet",)),
    Rule("2477", WORKTREES, ("git rev-list --count", "worktree.baseRef")),
    Rule(
        "2519",
        DOC_QUALITY,
        ("diff-only", "PASSED at"),
        ("A verdict assembled from a partial re-run is not a verdict",),
    ),
    Rule("2521", QUALITY, ("Satellite", "non_hermetic_test_closure")),
    Rule("2521", REGISTRY, ("Satellite", "non_hermetic_test_closure")),
    Rule("2521", FLUTTER_QUALITY, ("Satellite", "non_hermetic_test_closure")),
    Rule(
        "2532",
        WORKER_RULES,
        ("sha256:", "WATERMARK_PINNING_TESTS_DETECTED", ".agents/contract_sync.json"),
    ),
    Rule("2532", LIFECYCLE, ("sha256:",)),
    Rule(
        "2532",
        SYNC_CONTRACTS,
        ("sha256:", "WATERMARK_PINNING_TESTS_DETECTED", "--fail-on-pinned-tests"),
    ),
    Rule(
        "2535",
        LIFECYCLE,
        ("R7", "^- \\*\\*Status\\*\\*: Packaged"),
        ("sync_task_status.py epic <epic_dir> Packaged",),
    ),
    Rule("2535", PRINCIPAL, ("R7",)),
    Rule("2536", IMPLEMENTATION, (".agents/contract_sync.json", "commit before init")),
    Rule(
        "2536",
        WORKER_RULES,
        (".agents/contract_sync.json", "Contract Acknowledgement (Phase 4)"),
    ),
    Rule("2536", SAVE_CONTEXT, ("linked worktree", "GATE_LEDGER.md")),
    Rule("2565", FINISHING, ("follow-up",)),
    Rule("2567", SAVE_CONTEXT, ("temporary",)),
    Rule("2583", FINISHING, ("native exit tool",)),
    Rule("2583", WORKTREES, ("same native tool",)),
    Rule("2588", FINISHING, ("prove-tests", "--mark-gate4-complete")),
    Rule("2591", FINISHING, ("own question",)),
    Rule("2591", CHECK_TASKS, ("separate",)),
    *(
        Rule("2606", path, ("d3nexus resume-context",), BARE_COMMANDS)
        for path in (BRAINSTORMING, DESIGNER, IMPLEMENTATION)
    ),
    Rule("2606", IMPLEMENTATION, ("d3nexus dev-config",)),
    Rule("2631", WORKER_RULES, ("commits outside tasks",)),
)


def test_ob2_hp_01_the_lesson_reference_and_the_group_a_skills_carry_every_rule() -> (
    None
):
    """[OB2-HP-01] [Tier C - Integration] Consolidated UI/test reference and Group A workflow skills carry all required rules"""
    assert _lesson_problems() == [], "the lesson reference is wrong:\n" + "\n".join(
        _lesson_problems()
    )
    problems = _rule_problems(GROUP_A)
    assert problems == [], "a Group A rule is missing from its text:\n" + "\n".join(
        problems
    )


def test_ob2_hp_02_every_lesson_pointer_has_the_right_depth_and_resolves() -> None:
    """[OB2-HP-02] [Tier C - Integration] Every Group B skill pointer uses the exact relative directory depth and resolves on disk"""
    target_titles = {_anchor(title) for _, title in _headings(_read(LESSONS))}
    problems: list[str] = []
    for path, expected in POINTER_TARGETS.items():
        links = list(LESSON_LINK.finditer(_read(path)))
        if not links:
            problems.append(f"{path}: no link to ui-and-test-lessons.md")
        for link in links:
            resolved = (KIT / path).parent / link["path"]
            if link["path"] != expected:
                problems.append(f"{path}: links {link['path']}, not {expected}")
            if (
                not resolved.is_file()
                or resolved.resolve() != (KIT / LESSONS).resolve()
            ):
                problems.append(
                    f"{path}: {link['path']} does not resolve to the reference"
                )
            if link["anchor"] and link["anchor"] not in target_titles:
                problems.append(
                    f"{path}: {link['anchor']} is no heading of the reference"
                )
    assert problems == [], "a lesson pointer is wrong:\n" + "\n".join(problems)


def test_ob2_ec_01_the_commit_format_links_resolve_to_the_real_heading() -> None:
    """[OB2-EC-01] [Tier C - Integration] All stale #commit-message-format links in skills and the pinned test resolve to the real heading"""
    headings = {_anchor(title) for _, title in _headings(_read(CRITICAL_RULES))}
    problems = (
        []
        if COMMIT_ANCHOR in headings
        else [f"{CRITICAL_RULES}: no heading for {COMMIT_ANCHOR}"]
    )
    for path in (DESIGNER, FINISHING, DOC_BRAINSTORMING, TTO_TEST):
        text = _read(path)
        if "CRITICAL_RULES.md#commit-message-format)" in text:
            problems.append(f"{path}: still links the stale anchor")
        if COMMIT_LINK not in text:
            problems.append(f"{path}: does not link {COMMIT_LINK}")
    assert problems == [], "a commit-format link is stale:\n" + "\n".join(problems)


def test_ob2_st_01_the_packaging_exit_and_base_merge_texts_follow_the_transitions() -> (
    None
):
    """[OB2-ST-01] [Tier C - Integration] Packaging, worktree cleanup, and base-merge docs reflect actual script transitions"""
    finishing = _squash(_read(FINISHING))
    checklist = [
        line
        for line in _section(
            SAVE_CONTEXT,
            "7. Session-Close Checklist (Before Deleting a Temporary Folder)",
        )
        or []
        if re.match(r"\d+\. ", line)
    ]
    problems = _rule_problems(
        (
            Rule(
                "2535",
                LIFECYCLE,
                ("dated `Packaged (<date>)` Status", "R7", "rolls back on failure"),
                ("sync_task_status.py epic <epic_dir> Packaged",),
            ),
            Rule("2535", PRINCIPAL, ("dated `Packaged (<date>)` Status", "R7")),
            Rule(
                "2583",
                FINISHING,
                ('do not `cd` out and do not run `git -C "$MAIN_ROOT"`',),
            ),
            Rule(
                "2565",
                FINISHING,
                (
                    "scan the epic folder (English files only) for follow-up files",
                    "report the count of uncarded items",
                ),
            ),
            Rule(
                "2591",
                FINISHING,
                (
                    "ask whether the work is finished as its own question; never bundle it into a commit or ledger prompt",
                ),
            ),
            Rule("2591", CHECK_TASKS, ("separate",)),
            Rule(
                "2536",
                SAVE_CONTEXT,
                (
                    "From a linked worktree it writes `.devtool/GATE_LEDGER.md` inside that worktree",
                ),
            ),
        )
    )
    # 2588: after a base merge the proof is redone in this order, in one verifier brief.
    order = (
        "d3nexus prove-tests",
        "audit_epic.py --require-proof",
        "traceability",
        "the epic quality run",
        "--mark-gate4-complete",
    )
    positions = [finishing.find(step) for step in order]
    if -1 in positions or positions != sorted(positions):
        problems.append(
            f"{FINISHING}: the re-proof steps are missing or out of order: {positions}"
        )
    if len(checklist) != 4:
        problems.append(
            f"{SAVE_CONTEXT}: the session-close checklist has {len(checklist)} items, not 4"
        )
    assert problems == [], "a transition text is wrong:\n" + "\n".join(problems)


def test_ob2_ar_01_the_edited_texts_keep_their_caps_and_the_portable_commands() -> None:
    """[OB2-AR-01] [Tier C - Integration] Edited skills respect all existing word/byte caps and portable CLI command rules"""
    problems = [
        f"{path}: {words} words, cap {cap}"
        for path, cap in WORD_CAPS.items()
        if (words := len(_read(path).split())) > cap
    ]
    problems.extend(
        f"{path}: {size} bytes, cap {cap}"
        for path, cap in BYTE_CAPS.items()
        if (size := len(_read(path).encode("utf-8"))) > cap
    )
    for path in (BRAINSTORMING, DESIGNER, IMPLEMENTATION):
        problems.extend(
            f"{path}: still shows {command!r}"
            for command in BARE_COMMANDS
            if command in _read(path)
        )
    if "dev_config.py resolve" not in _read(IMPLEMENTATION):
        problems.append(f"{IMPLEMENTATION}: the 'dev_config.py resolve' prose is gone")
    assert problems == [], "a cap or a command rule is broken:\n" + "\n".join(problems)


def test_ob2_fr_01_the_recovery_rules_for_blocks_partial_audits_and_new_rules_stand() -> (
    None
):
    """[OB2-FR-01] [Tier C - Integration] Recovery guidance for blocked regressions, partial doc re-audits, and unverified notes is explicit"""
    blocked = _squash(
        " ".join(
            _section(
                WORKER_RULES, "A Task Blocked by a Regression Outside Its Allowed Files"
            )
            or []
        )
    )
    problems = (
        []
        if blocked
        else [
            f"{WORKER_RULES}: not exactly one section 'A Task Blocked by a Regression Outside Its Allowed Files'"
        ]
    )
    problems.extend(
        f"{WORKER_RULES}: that section lacks {word!r}"
        for word in ("product code, test double, or both?", "trigger, not a cause")
        if blocked and word not in blocked
    )
    problems.extend(
        _rule_problems(
            (
                Rule(
                    "2519",
                    DOC_QUALITY,
                    (
                        "PASSED at <state>; N corrections applied after, not re-audited",
                        "Check 3 diff-only second pass",
                        "Check each Check 3 finding against the source",
                    ),
                ),
                *(
                    Rule(
                        "2521",
                        path,
                        (
                            "Before releasing a new `BLOCKED` manifest rule",
                            "known Satellite manifests",
                        ),
                    )
                    for path in (QUALITY, FLUTTER_QUALITY)
                ),
                Rule(
                    "2521",
                    REGISTRY,
                    (
                        "Known Satellite Manifests Validated Before a New `BLOCKED` Rule",
                        "known Satellite manifests",
                    ),
                ),
            )
        )
    )
    registry_anchors = {_anchor(title) for _, title in _headings(_read(REGISTRY))}
    for path in (QUALITY, FLUTTER_QUALITY):
        anchors = {m["anchor"] for m in REGISTRY_LINK.finditer(_read(path))}
        problems.extend(
            f"{path}: links {anchor}, which is no heading of {REGISTRY}"
            for anchor in sorted(anchors - registry_anchors)
        )
        if not anchors:
            problems.append(f"{path}: no link to the registry rule")
    assert problems == [], "a recovery rule is missing:\n" + "\n".join(problems)

#!/usr/bin/env python3
"""Packaged epic packaging and revision tool.

Usage:
  package_epic.py <epic_dir> [--revise] [--reason <text>] [--base-branch <branch>] [--open-note <note> ...]

Validates epic readiness with check_epic_readiness.py, anchors handoff.md
to the current HEAD commit, and preserves Open Notes while recording a
re-anchoring history under ## Revisions.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(KIT_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(KIT_SCRIPTS_DIR))

import _state_envelope  # noqa: E402
import resume_context  # noqa: E402

TEMPLATE_PATH = (
    REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "handoff-template.md"
)
READINESS_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "check_epic_readiness.py"
)
SYNC_STATUS_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "sync_task_status.py"
)

sys.path.insert(0, str(Path(__file__).parent))
from _epic_docs import iter_task_files, resolve_design_specs, resolve_epic_doc

try:
    from sync_task_status import find_epic_slug, render_epic_tasks
except ImportError:
    find_epic_slug = None  # type: ignore[assignment]
    render_epic_tasks = None  # type: ignore[assignment]


def resolve_root() -> Path:
    res = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return Path(res.stdout.strip())
    return Path.cwd()


def _git_has_commits(root: Path) -> bool:
    if not (root / ".git").exists():
        return False
    res = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def _git_branch_exists(root: Path, branch: str) -> bool:
    if not (root / ".git").exists():
        return True
    for ref in (
        f"refs/heads/{branch}",
        f"refs/remotes/origin/{branch}",
        f"{branch}^{{commit}}",
    ):
        res = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return True
    return False


def resolve_base_branch(root: Path, epic_dir: str, cli_base: str | None) -> str:
    verify_git = _git_has_commits(root)
    if cli_base:
        cleaned = cli_base.strip()
        if verify_git and not _git_branch_exists(root, cleaned):
            raise ValueError(
                f"Base branch '{cleaned}' does not exist in git repository {root}"
            )
        return cleaned
    epic_path = root / ".devtool" / "epic" / epic_dir
    doc = resolve_epic_doc(epic_path, epic_dir)
    if doc is not None:
        m = re.search(
            r"^-\s*\*\*Base Branch\*\*:\s*`?([^`\s\n]+)`?",
            doc.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        if m:
            doc_base = m.group(1).strip()
            if verify_git and not _git_branch_exists(root, doc_base):
                raise ValueError(
                    f"Base branch '{doc_base}' declared in HLD does not exist in git repository {root}"
                )
            return doc_base
    if verify_git:
        origin_head = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "symbolic-ref",
                "--quiet",
                "--short",
                "refs/remotes/origin/HEAD",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if origin_head.returncode == 0 and origin_head.stdout.strip():
            cand = origin_head.stdout.strip().removeprefix("origin/")
            if cand and _git_branch_exists(root, cand):
                return cand
        for candidate in ("main", "develop", "master"):
            if _git_branch_exists(root, candidate):
                return candidate
        cur_branch = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if cur_branch.returncode == 0:
            cur = cur_branch.stdout.strip()
            if cur and cur != "HEAD" and _git_branch_exists(root, cur):
                return cur
    return "main"


_READ_FIRST_RE = re.compile(r"(## Read First\n)(.*?)(\n## |\Z)", re.DOTALL)
_VI_MD_INLINE_RE = re.compile(
    r"\s*(?:/|,|\band\b|\bvà\b)?\s*`?[^\s`()]*\.vi\.md`?",
    re.IGNORECASE,
)


def _sanitize_read_first_english_only(text: str) -> str:
    """Strip *.vi.md paths from ## Read First so AI coder handoffs read English SSOT only."""
    match = _READ_FIRST_RE.search(text)
    if not match or ".vi.md" not in match.group(2):
        return text

    header, body, tail = match.group(1), match.group(2), match.group(3)
    trailing_nl = len(body) - len(body.rstrip("\n"))
    kept_lines: list[str] = []
    for line in body.splitlines():
        if ".vi.md" not in line:
            kept_lines.append(line)
            continue
        cleaned = _VI_MD_INLINE_RE.sub("", line)
        cleaned = re.sub(r"\(\s*\)", "", cleaned)
        cleaned = re.sub(r" {2,}", " ", cleaned).rstrip()
        if ".vi.md" not in cleaned and re.search(r"\.md\b", cleaned):
            kept_lines.append(cleaned)

    renumbered: list[str] = []
    item_num = 1
    for line in kept_lines:
        m_num = re.match(r"^(\s*)\d+\.(\s+.*)$", line)
        if m_num:
            renumbered.append(f"{m_num.group(1)}{item_num}.{m_num.group(2)}")
            item_num += 1
        else:
            renumbered.append(line)

    new_body = "\n".join(renumbered).rstrip("\n") + ("\n" * trailing_nl)
    return text[: match.start()] + header + new_body + tail + text[match.end() :]


def _is_stage3_active(root: Path, epic_path: Path, epic_slug: str) -> bool:
    """Return True when Gate 3 was recorded or any task entered in-progress/review/done."""
    active_statuses = {"in-progress", "review", "done"}
    for task_file in iter_task_files(epic_path):
        txt = task_file.read_text(encoding="utf-8")
        if txt.startswith("---"):
            fm = txt.split("\n---", 1)[0]
            m = re.search(r'^status:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            if m and m.group(1).strip() in active_statuses:
                return True

    norm_slug = _state_envelope._sanitize_epic_slug(epic_slug)
    for dt_dir in _state_envelope.resolve_shared_devtool_dirs(root):
        ledger_jsonl = dt_dir / "state" / "gate_ledger.jsonl"
        if ledger_jsonl.is_file():
            for raw in ledger_jsonl.read_text(encoding="utf-8").splitlines():
                if not raw.strip():
                    continue
                try:
                    entry = json.loads(raw)
                except Exception:
                    continue
                if entry.get("gate") == 3 and (
                    _state_envelope._sanitize_epic_slug(str(entry.get("epic", "")))
                    == norm_slug
                ):
                    return True
        ledger_md = dt_dir / "state" / "GATE_LEDGER.md"
        if ledger_md.is_file():
            md_txt = ledger_md.read_text(encoding="utf-8")
            if re.search(
                rf"\bGate\s*3\b.*{re.escape(norm_slug)}|{re.escape(norm_slug)}.*\bGate\s*3\b",
                md_txt,
            ):
                return True
    return False


def _apply_doc_names(
    text: str,
    epic_dir: str,
    *,
    source_spec: str | None = None,
    hld_doc_name: str | None = None,
    bdd_doc_name: str | None = None,
) -> str:
    if source_spec is not None:
        text = text.replace("<source spec>.en.md", source_spec).replace(
            "<source spec>.md", source_spec
        )
    if hld_doc_name is not None:
        text = re.sub(
            rf"(?<![A-Za-z0-9_.-]){re.escape(epic_dir)}(?:\.en)?\.md\b",
            hld_doc_name,
            text,
        )
    if bdd_doc_name is not None:
        text = re.sub(r"\bbdd_scenarios(?:\.en)?\.md\b", bdd_doc_name, text)
    return text


def render_initial_handoff(
    template_path: Path,
    epic_dir: str,
    epic_slug: str,
    design_commit: str,
    base_branch: str,
    today_iso: str,
    open_notes: list[str] | None = None,
    *,
    task_count: int | None = None,
    source_spec: str | None = None,
    creator_pic: str | None = None,
    hld_doc_name: str | None = None,
    bdd_doc_name: str | None = None,
    queued: bool = False,
) -> str:
    template = template_path.read_text(encoding="utf-8")
    resolved_pic = (creator_pic or "").strip() or "unknown"
    dir_cell_guard = "__IDENT_PLACEHOLDER_EPIC_DIR__"
    slug_cell_guard = "__IDENT_PLACEHOLDER_EPIC_SLUG__"
    text = template.replace("| `<epic_dir>` |", dir_cell_guard).replace(
        "| `<epic_slug>` |", slug_cell_guard
    )
    text = text.replace("<epic_slug value>", epic_slug)
    text = text.replace("<epic_dir value>", epic_dir)
    text = text.replace("<epic_slug>", epic_slug)
    text = text.replace("<epic_dir>", epic_dir)
    text = text.replace(dir_cell_guard, "| `<epic_dir>` |").replace(
        slug_cell_guard, "| `<epic_slug>` |"
    )
    text = text.replace("<profile_account_id>", resolved_pic)
    text = text.replace("<YYYY-MM-DD>", today_iso)
    text = text.replace("<sha>", design_commit)
    text = text.replace("<base_branch>", base_branch)
    if task_count is not None:
        text = text.replace("<N>", str(task_count))
    text = _apply_doc_names(
        text,
        epic_dir,
        source_spec=source_spec,
        hld_doc_name=hld_doc_name,
        bdd_doc_name=bdd_doc_name,
    )

    if open_notes:
        notes_str = "\n".join(f"- {n}" for n in open_notes)
        text = re.sub(
            r"<What the design session knows[^>]+>",
            notes_str,
            text,
        )
    else:
        text = re.sub(
            r"<What the design session knows[^>]+>",
            "None",
            text,
        )

    rev_init = f"- **{today_iso} (`{design_commit}`)**: Initial Stage 2 packaging"
    text = text.replace(
        "- **<YYYY-MM-DD> (`<sha>`)**: Initial Stage 2 packaging",
        rev_init,
    )

    if queued:
        text = _with_queued_promote_note(text, epic_dir, True)

    return _sanitize_read_first_english_only(text)


def revise_handoff_text(
    handoff_text: str,
    design_commit: str,
    reason: str,
    today_iso: str,
    *,
    task_count: int | None = None,
    source_spec: str | None = None,
    epic_dir: str | None = None,
    hld_doc_name: str | None = None,
    bdd_doc_name: str | None = None,
    base_branch: str | None = None,
    open_notes: list[str] | None = None,
    queued: bool | None = None,
) -> str:
    old_sha_match = re.search(
        r"^-\s*\*\*Design commit\*\*:\s*`?([^`\s\n]+)`?", handoff_text, re.MULTILINE
    )
    old_sha = old_sha_match.group(1).strip() if old_sha_match else "unknown"

    text = handoff_text
    if queued is not None:
        text = _with_queued_promote_note(text, epic_dir or "<epic_dir>", queued)
    if task_count is not None:
        text = text.replace("<N>", str(task_count))
        text = re.sub(
            r"(Its Kanban Tasks Breakdown lists the )\d+( tasks\.)",
            rf"\g<1>{task_count}\g<2>",
            text,
        )
    if epic_dir is not None:
        text = _apply_doc_names(
            text,
            epic_dir,
            source_spec=source_spec,
            hld_doc_name=hld_doc_name,
            bdd_doc_name=bdd_doc_name,
        )
    elif source_spec is not None:
        text = text.replace("<source spec>.en.md", source_spec).replace(
            "<source spec>.md", source_spec
        )

    text = re.sub(
        r"^(-\s*\*\*Packaged\*\*:\s*)(.*)$",
        rf"\g<1>{today_iso}",
        text,
        flags=re.MULTILINE,
    )

    text = re.sub(
        r"^(-\s*\*\*Design commit\*\*:\s*)(.*)$",
        rf"\g<1>`{design_commit}`",
        text,
        flags=re.MULTILINE,
    )

    if base_branch:
        text = re.sub(
            r"^(-\s*\*\*Base branch\*\*:\s*)(.*)$",
            rf"\g<1>`{base_branch}`",
            text,
            flags=re.MULTILINE,
        )
        text = re.sub(
            r"git log \S+\.\.\S+(\s+--\s+\.devtool/epic/)",
            rf"git log {design_commit}..{base_branch}\g<1>",
            text,
        )
    text = re.sub(
        r"git log \S+\.\.",
        f"git log {design_commit}..",
        text,
    )

    if open_notes:
        notes_block = "\n".join(f"- {note}" for note in open_notes)
        text = re.sub(
            r"(## Open Notes\n\n?)(.*?)(\n## |\Z)",
            lambda m: f"{m.group(1)}{notes_block}\n{m.group(3)}",
            text,
            count=1,
            flags=re.DOTALL,
        )

    if "[Revisions](#revisions)" not in text:
        text = text.replace(
            "- [Open Notes](#open-notes)\n",
            "- [Open Notes](#open-notes)\n- [Revisions](#revisions)\n",
        )

    rev_bullet = f"- **{today_iso} (`{old_sha}` -> `{design_commit}`)**: {reason}"
    if "## Revisions\n" in text:
        m_rev = re.search(r"## Revisions\n", text)
        if m_rev:
            idx = m_rev.end()
            m_next = re.search(r"\n## ", text[idx:])
            if m_next:
                sec_end = idx + m_next.start()
                rev_body = text[idx:sec_end].rstrip()
                text = (
                    text[:idx]
                    + (rev_body + "\n" if rev_body.strip() else "\n")
                    + rev_bullet
                    + "\n"
                    + text[sec_end:]
                )
            else:
                text = text.rstrip() + "\n" + rev_bullet + "\n"
    else:
        if "## Rules for the Receiving Agent" in text:
            text = text.replace(
                "## Rules for the Receiving Agent",
                f"## Revisions\n\n{rev_bullet}\n\n## Rules for the Receiving Agent",
            )
        else:
            text = text.rstrip() + f"\n\n## Revisions\n\n{rev_bullet}\n"

    return _sanitize_read_first_english_only(text)


def update_epic_status_to_packaged(root: Path, epic_dir: str, today_iso: str) -> None:
    epic_path = root / ".devtool" / "epic" / epic_dir
    doc_path = resolve_epic_doc(epic_path, epic_dir)
    if doc_path is None:
        return
    content = doc_path.read_text(encoding="utf-8")
    m = re.search(
        r"^(-\s*\*\*Status\*\*:\s*)(.*)$",
        content,
        re.MULTILINE,
    )
    if m:
        cur_status = m.group(2).strip().strip("`").strip('"')
        new_status: str | None = None
        if cur_status.lower().startswith("queued"):
            behind = re.search(r"\bbehind\s+(.+)$", cur_status, re.IGNORECASE)
            new_status = f"Packaged ({today_iso}) — queued" + (
                f" behind {behind.group(1).strip()}" if behind else ""
            )
        elif not any(
            cur_status.lower().startswith(p)
            for p in ("packaged", "in progress", "done")
        ):
            new_status = f"Packaged ({today_iso})"
        if new_status is not None:
            content = content[: m.start(2)] + new_status + content[m.end(2) :]
            doc_path.write_text(content, encoding="utf-8")


QUEUED_PROMOTE_NOTE = (
    "Queued: run promote first — run sync_task_status.py check-prereqs, "
    "check-conflicts, and sync_task_status.py promote <epic_dir> before Gate 3"
)
_NEXT_LINE_RE = re.compile(r"^(-\s*\*\*Next\*\*:.*)$", re.MULTILINE)
_QUEUED_NOTE_LINE_RE = re.compile(r"^- Queued: run promote first.*\n", re.MULTILINE)


def _epic_has_backlog_tasks(epic_path: Path) -> bool:
    """Return True when any task file of the epic still carries `status: backlog`."""
    for task_file in iter_task_files(epic_path):
        txt = task_file.read_text(encoding="utf-8")
        if txt.startswith("---"):
            fm = txt.split("\n---", 1)[0]
            m = re.search(r'^status:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            if m and m.group(1).strip().lower() == "backlog":
                return True
    return False


def _with_queued_promote_note(handoff_text: str, epic_dir: str, queued: bool) -> str:
    """Add the queued promote bullet under `## Status` when queued, strip it otherwise."""
    note = f"- {QUEUED_PROMOTE_NOTE.replace('<epic_dir>', epic_dir)}"
    stripped = _QUEUED_NOTE_LINE_RE.sub("", handoff_text)
    if not queued:
        return stripped
    return _NEXT_LINE_RE.sub(lambda m: f"{m.group(1)}\n{note}", stripped, count=1)


def _verify_packaged_hld_status(
    root: Path, epic_dir: str, *, reanchoring: bool
) -> None:
    """Fail closed when the freshly written HLD Status and handoff.md break readiness R7."""
    import check_epic_readiness

    ctx = check_epic_readiness.load_context(root, epic_dir, reanchoring=reanchoring)
    failures = [
        f"R7 {f.message}"
        for f in check_epic_readiness.check_metadata(ctx)
        if f.check == "R7" and f.severity == "FAIL"
    ]
    if failures:
        raise RuntimeError(
            "Post-write readiness R7 check failed; packaging rolled back: "
            + "; ".join(failures)
        )


def _assert_epic_unstarted_for_reground(
    root: Path, epic_path: Path, epic_slug: str
) -> None:
    """Raise ValueError if any task of this epic entered in-progress, review, or done."""
    started_statuses = {"in-progress", "in_progress", "review", "done"}
    norm_slug = epic_slug.strip().lower().replace("_", "-")
    for task_file in iter_task_files(epic_path):
        txt = task_file.read_text(encoding="utf-8")
        if txt.startswith("---"):
            fm = txt.split("\n---", 1)[0]
            m = re.search(r'^status:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            if m and m.group(1).strip().lower() in started_statuses:
                raise ValueError(
                    f"Cannot --reground epic '{epic_path.name}': task '{task_file.name}' "
                    f"has status '{m.group(1).strip()}' (expected 0 tasks in in-progress, review, or done)."
                )
    for fdir in (
        root / ".devtool" / "features",
        root / ".devtool" / "features" / "done",
    ):
        if not fdir.is_dir():
            continue
        for mfile in iter_task_files(fdir):
            txt = mfile.read_text(encoding="utf-8")
            if not txt.startswith("---"):
                continue
            fm = txt.split("\n---", 1)[0]
            m_ep = re.search(r'^epic:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            if not m_ep or m_ep.group(1).strip().lower().replace("_", "-") != norm_slug:
                continue
            m_st = re.search(r'^status:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
            st_val = (
                m_st.group(1).strip().lower()
                if m_st
                else ("done" if fdir.name == "done" else "")
            )
            if st_val in started_statuses:
                raise ValueError(
                    f"Cannot --reground epic '{epic_path.name}': mirror task '{mfile.name}' "
                    f"has status '{st_val}' (expected 0 tasks in in-progress, review, or done)."
                )


def package_epic(
    root: Path,
    epic_dir: str,
    *,
    revise: bool = False,
    reground: bool = False,
    reason: str = "",
    base_branch: str | None = None,
    open_notes: list[str] | None = None,
    force: bool = False,
) -> Path:
    epic_path = root / ".devtool" / "epic" / epic_dir
    if not epic_path.is_dir():
        raise FileNotFoundError(f"Epic directory not found: {epic_path}")

    is_update = revise or reground
    handoff_file = epic_path / "handoff.md"
    if is_update and not handoff_file.is_file():
        flag_name = "--reground" if reground else "--revise"
        raise ValueError(f"handoff.md does not exist; run without {flag_name} first")
    if not is_update and handoff_file.is_file() and not force:
        raise ValueError(
            f"handoff.md already exists for epic '{epic_dir}'. "
            'Use --revise --reason "<text>" to update an existing handoff record, '
            "--reground to re-anchor an unstarted epic, or --force to overwrite."
        )

    epic_slug_hint = (
        find_epic_slug(root, epic_dir) if find_epic_slug is not None else None
    ) or epic_dir.replace("_", "-")

    if reground:
        _assert_epic_unstarted_for_reground(root, epic_path, epic_slug_hint)
        if render_epic_tasks is not None:
            render_epic_tasks(root, epic_dir)
        elif SYNC_STATUS_SCRIPT.is_file():
            sync_proc = subprocess.run(
                [sys.executable, str(SYNC_STATUS_SCRIPT), "render", epic_dir],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            if sync_proc.returncode != 0:
                raise RuntimeError(
                    f"Failed to re-sync task mirrors during --reground: {sync_proc.stderr.strip()}"
                )

    # Validate base branch upfront so invalid --base-branch fails fast before readiness/writes
    resolved_base = resolve_base_branch(root, epic_dir, base_branch)

    stage3_post_design = (
        revise and not reground and _is_stage3_active(root, epic_path, epic_slug_hint)
    )

    # 1. Run check_epic_readiness.py
    readiness_cmd = [sys.executable, str(READINESS_SCRIPT)]
    if stage3_post_design:
        readiness_cmd.append("--post-design")
    if is_update:
        readiness_cmd.append("--reanchoring")
    readiness_cmd.append(epic_dir)
    readiness_proc = subprocess.run(
        readiness_cmd,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if readiness_proc.returncode != 0:
        if readiness_proc.stdout:
            sys.stderr.write(readiness_proc.stdout)
        if readiness_proc.stderr:
            sys.stderr.write(readiness_proc.stderr)
        raise RuntimeError("Epic readiness check failed; cannot package epic.")

    # 2. Resolve design commit SHA
    res_sha = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    design_commit = (
        res_sha.stdout.strip()
        if res_sha.returncode == 0 and res_sha.stdout.strip()
        else "uncommitted"
    )

    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    epic_slug = (
        find_epic_slug(root, epic_dir)
        if find_epic_slug is not None
        else epic_dir.replace("_", "-")
    ) or epic_dir.replace("_", "-")

    task_count = len(iter_task_files(epic_path))
    hld_doc = resolve_epic_doc(epic_path, epic_dir)
    bdd_doc = resolve_epic_doc(epic_path, "bdd_scenarios")
    excluded_docs = {p.name for p in (hld_doc, bdd_doc) if p is not None}
    spec_candidates = [p.name for p in resolve_design_specs(epic_path)]
    if not spec_candidates:
        spec_candidates = sorted(
            p.name
            for p in epic_path.glob("*.md")
            if not p.name.endswith(".vi.md")
            and p.name not in excluded_docs
            and "spec" in p.name.lower()
        )
    source_spec = spec_candidates[0] if spec_candidates else None
    hld_doc_name = hld_doc.name if hld_doc is not None else None
    bdd_doc_name = bdd_doc.name if bdd_doc is not None else None

    creator_pic = resume_context.detect_current_profile(root) or os.environ.get(
        "USER", "unknown"
    )

    queued = _epic_has_backlog_tasks(epic_path)
    prior_hld_text = (
        hld_doc.read_text(encoding="utf-8") if hld_doc is not None else None
    )
    prior_handoff_text = (
        handoff_file.read_text(encoding="utf-8") if handoff_file.is_file() else None
    )

    try:
        if not is_update:
            update_epic_status_to_packaged(root, epic_dir, today_iso)
            tpl = TEMPLATE_PATH
            if not tpl.is_file():
                tpl = (
                    root
                    / "skills"
                    / "dev-lifecycle"
                    / "references"
                    / "handoff-template.md"
                )
            if not tpl.is_file():
                raise FileNotFoundError(
                    f"handoff-template.md not found at {TEMPLATE_PATH}"
                )
            content = render_initial_handoff(
                tpl,
                epic_dir,
                epic_slug,
                design_commit,
                resolved_base,
                today_iso,
                open_notes=open_notes,
                task_count=task_count,
                source_spec=source_spec,
                creator_pic=creator_pic,
                hld_doc_name=hld_doc_name,
                bdd_doc_name=bdd_doc_name,
                queued=queued,
            )
            handoff_file.write_text(content, encoding="utf-8")
        else:
            existing = handoff_file.read_text(encoding="utf-8")
            effective_base: str | None = (
                resolved_base if (base_branch or reground) else None
            )
            if effective_base is None:
                m_ex_base = re.search(
                    r"^-\s*\*\*Base branch\*\*:\s*`?([^`\s\n]+)`?",
                    existing,
                    re.MULTILINE,
                )
                ex_base = m_ex_base.group(1).strip() if m_ex_base else ""
                if (
                    ex_base
                    and _git_has_commits(root)
                    and not _git_branch_exists(root, ex_base)
                ):
                    effective_base = resolved_base
            effective_reason = reason
            if reground:
                base_sha = design_commit
                if _git_has_commits(root):
                    b_res = subprocess.run(
                        ["git", "-C", str(root), "rev-parse", "--short", resolved_base],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if b_res.returncode == 0 and b_res.stdout.strip():
                        base_sha = b_res.stdout.strip()
                prefix = f"[Regrounded onto `{resolved_base}` (`{base_sha}`)]"
                effective_reason = f"{prefix} {reason}".strip() if reason else prefix
            revised = revise_handoff_text(
                existing,
                design_commit,
                effective_reason,
                today_iso,
                task_count=task_count,
                source_spec=source_spec,
                epic_dir=epic_dir,
                hld_doc_name=hld_doc_name,
                bdd_doc_name=bdd_doc_name,
                base_branch=effective_base,
                open_notes=open_notes,
                queued=queued,
            )
            if "<profile_account_id>" in revised:
                revised = revised.replace("<profile_account_id>", creator_pic)
            handoff_file.write_text(revised, encoding="utf-8")
        _verify_packaged_hld_status(root, epic_dir, reanchoring=is_update)
    except Exception:
        if hld_doc is not None and prior_hld_text is not None:
            hld_doc.write_text(prior_hld_text, encoding="utf-8")
        if prior_handoff_text is None:
            handoff_file.unlink(missing_ok=True)
        else:
            handoff_file.write_text(prior_handoff_text, encoding="utf-8")
        raise

    _state_envelope.clear_pending_decision(root, epic_slug)
    try:
        mode_tag = "reground" if reground else ("revise" if revise else "initial")
        _state_envelope.update_epic_heartbeat(
            root,
            epic_slug,
            stage="Stage 2: Packaged & Ready",
            sub_step="packaged",
            sub_step_detail=f"Packaged handoff.md ({task_count} tasks)",
            last_event=f"package_epic {epic_slug} ({mode_tag}) -> handoff.md",
        )
    except Exception as err:
        sys.stderr.write(f"warning: failed to update epic heartbeat: {err}\n")
    return handoff_file


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Packaged epic packaging and revision tool."
    )
    parser.add_argument("epic_dir", help="Epic directory under .devtool/epic/")
    parser.add_argument(
        "--revise", action="store_true", help="Re-anchor handoff.md to current HEAD"
    )
    parser.add_argument(
        "--reground",
        action="store_true",
        help="Re-ground an unstarted packaged epic to current base branch HEAD and re-sync task mirrors",
    )
    parser.add_argument(
        "--reason", type=str, default="", help="Reason for re-anchoring (--revise)"
    )
    parser.add_argument(
        "--base-branch", type=str, default=None, help="Base branch name"
    )
    parser.add_argument(
        "--open-note", action="append", help="Custom notes to add under ## Open Notes"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing handoff.md without --revise",
    )

    args = parser.parse_args()

    if args.revise and not args.reground and not args.reason.strip():
        sys.stderr.write("error: --reason is required when --revise is set\n")
        sys.exit(2)

    is_update = args.revise or args.reground
    root = resolve_root()
    handoff_file = root / ".devtool" / "epic" / args.epic_dir / "handoff.md"
    if is_update and not handoff_file.is_file():
        flag_name = "--reground" if args.reground else "--revise"
        sys.stderr.write(
            f"error: handoff.md does not exist; run without {flag_name} first\n"
        )
        sys.exit(2)
    if not is_update and handoff_file.is_file() and not args.force:
        sys.stderr.write(
            f"error: handoff.md already exists for epic '{args.epic_dir}'. "
            'Use --revise --reason "<text>" to update, --reground to re-anchor an unstarted epic, '
            "or --force to overwrite.\n"
        )
        sys.exit(1)

    try:
        out = package_epic(
            root,
            args.epic_dir,
            revise=args.revise,
            reground=args.reground,
            reason=args.reason.strip(),
            base_branch=args.base_branch,
            open_notes=args.open_note,
            force=args.force,
        )
        action = (
            "Regrounded"
            if args.reground
            else ("Revised" if args.revise else "Packaged")
        )
        print(f"{action} epic '{args.epic_dir}' -> {out}")
    except (RuntimeError, FileNotFoundError, ValueError) as err:
        sys.stderr.write(f"error: {err}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()

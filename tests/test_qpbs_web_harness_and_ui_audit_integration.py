"""Tier C integration tests for Task 01: Web Playwright harness and UI audit hardening.

Covers: QPBS-HP-01, QPBS-EC-01, QPBS-ST-01, QPBS-AR-01, QPBS-FR-01.
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_SCRIPTS_DIR = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"

if str(WEB_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_SCRIPTS_DIR))

import audit_ui_state_and_styles as ui_audit  # noqa: E402
import run_playwright_harness as pw_harness  # noqa: E402


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(
        ["git", "config", "user.email", "qpbs@example.com"], cwd=repo, check=True
    )
    subprocess.run(["git", "config", "user.name", "QPBS Test"], cwd=repo, check=True)


def _commit_all(repo: Path, message: str = "init") -> None:
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, check=True)


def _snapshot_devtool_state(repo_root: Path) -> dict[str, bytes]:
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snapshot: dict[str, bytes] = {}
    for path in sorted(state_dir.rglob("*")):
        if not path.is_file():
            continue
        name = path.name
        if (
            name in {"quality_active.json", ".quality_active.lock"}
            or fnmatch.fnmatch(name, "*.lock")
            or fnmatch.fnmatch(name, "*.tmp")
            or fnmatch.fnmatch(name, ".tmp-*")
        ):
            continue
        rel = path.relative_to(state_dir).as_posix()
        try:
            snapshot[rel] = path.read_bytes()
        except OSError:
            continue
    return snapshot


def test_qpbs_hp_01_playwright_remainder_and_clean_reduplicatives(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-HP-01] [Tier C - Integration] Forward dashed --test-cmd flags via argparse.REMAINDER and pass clean Vietnamese reduplicative prose with live-store sentinel intact."""
    proj = tmp_path / "clean_web"
    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "styles.css").write_text(
        ".hero-card { padding: 16px; }\n", encoding="utf-8"
    )
    (src_dir / "index.html").write_text(
        "<!DOCTYPE html>\n"
        "<html>\n"
        '<head><link rel="stylesheet" href="styles.css"></head>\n'
        '<body><div class="hero-card">Chạy song song và từ từ tăng tốc</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )

    captured_direct = proj / "captured_direct.json"
    captured_sep = proj / "captured_sep.json"
    stub_script = (
        "import json, pathlib, sys; "
        "pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding='utf-8')"
    )

    pre_snapshot = _snapshot_devtool_state(REPO_ROOT)

    rc_direct = pw_harness.main(
        [
            "--cwd",
            str(proj),
            "--test-cmd",
            sys.executable,
            "-c",
            stub_script,
            str(captured_direct),
            "--no-install",
            "--project",
            "chromium",
        ]
    )
    assert rc_direct == 0
    assert json.loads(captured_direct.read_text(encoding="utf-8")) == [
        "--no-install",
        "--project",
        "chromium",
    ]

    rc_sep = pw_harness.main(
        [
            "--cwd",
            str(proj),
            "--test-cmd",
            "--",
            sys.executable,
            "-c",
            stub_script,
            str(captured_sep),
            "--no-install",
            "--project",
            "chromium",
        ]
    )
    assert rc_sep == 0
    assert json.loads(captured_sep.read_text(encoding="utf-8")) == [
        "--no-install",
        "--project",
        "chromium",
    ]

    review = ui_audit.run_all_ui_reviews(repo_root=proj)
    assert review["status"] == "PASS", f"Expected PASS, got {review}"
    assert review["total_findings"] == 0
    assert review["findings"] == []

    post_snapshot = _snapshot_devtool_state(REPO_ROOT)
    assert post_snapshot == pre_snapshot


def test_qpbs_ec_01_excluded_dirs_public_css_spaced_classname_and_reduplicatives(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-EC-01] [Tier C - Integration] Exclude .next/.svelte-kit/.nuxt, keep public stylesheets, catch spaced className assignments, and flag true duplicates after allowlisted reduplicatives."""
    proj = tmp_path / "edge_web"
    for build_dir, filename, cls in (
        (".next", "out.html", "next-build-orphan"),
        (".svelte-kit", "generated.html", "svelte-build-orphan"),
        (".nuxt", "app.html", "nuxt-build-orphan"),
    ):
        d = proj / build_dir
        d.mkdir(parents=True, exist_ok=True)
        (d / filename).write_text(f'<div class="{cls}">Built</div>\n', encoding="utf-8")

    (proj / "public").mkdir(parents=True, exist_ok=True)
    (proj / "public" / "styles.css").write_text(
        ".pub-btn { padding: 8px; }\n", encoding="utf-8"
    )
    (proj / "public" / "bundle.js").write_text(
        "el.className = 'public-js-orphan';\n", encoding="utf-8"
    )
    (proj / "vendor").mkdir(parents=True, exist_ok=True)
    (proj / "vendor" / "lib.js").write_text(
        "el.className = 'vendor-js-orphan';\n", encoding="utf-8"
    )

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "widget.min.js").write_text(
        "el.className = 'minified-js-orphan';\n", encoding="utf-8"
    )
    (src_dir / "view.js").write_text(
        "el.className = 'ghost-badge';\nconst subclass = 'ignored';\n",
        encoding="utf-8",
    )
    (src_dir / "page.html").write_text(
        '<button class="pub-btn">luôn luôn và mãi mãi hello hello</button>\n',
        encoding="utf-8",
    )

    review = ui_audit.run_all_ui_reviews(repo_root=proj)
    findings = review["findings"]

    for f in findings:
        rel = str(f.get("file", ""))
        assert not rel.startswith((".next/", ".svelte-kit/", ".nuxt/")), (
            f"Excluded build dir leaked finding: {f}"
        )

    orphans = [f for f in findings if f["category"] == "orphaned_class"]
    assert not any(
        f.get("file") == "src/page.html" and f.get("class") == "pub-btn"
        for f in orphans
    ), f"Expected public/styles.css to define .pub-btn, got {orphans}"
    assert not any(
        f.get("file") in {"public/bundle.js", "vendor/lib.js", "src/widget.min.js"}
        for f in orphans
    ), f"Expected vendor/public/min.js scripts excluded, got {orphans}"
    assert any(
        f.get("file") == "src/view.js" and f.get("class") == "ghost-badge"
        for f in orphans
    ), f"Expected ghost-badge orphaned_class on src/view.js, got {orphans}"
    assert not any(
        f.get("file") == "src/view.js" and f.get("class") == "ignored" for f in orphans
    ), f"Expected subclass assignment ignored, got {orphans}"

    dups = [
        f
        for f in findings
        if f["category"] == "duplicate_text" and f.get("file") == "src/page.html"
    ]
    assert len(dups) == 1, f"Expected exactly 1 duplicate_text finding, got {dups}"
    assert dups[0]["duplicate_phrase"].lower() == "hello"
    assert not any(d["duplicate_phrase"].lower() in {"luôn", "mãi"} for d in dups)


def test_qpbs_st_01_per_page_stylesheet_scoping_and_fallbacks(tmp_path: Path) -> None:
    """Scenario: [QPBS-ST-01] [Tier C - Integration] Scope orphaned_class to page-linked local sheets on standalone documents and fall back to repo-wide sheets otherwise."""
    proj = tmp_path / "scope_web"
    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "a.css").write_text(".only-in-a { color: red; }\n", encoding="utf-8")
    (src_dir / "b.css").write_text(".only-in-b { color: blue; }\n", encoding="utf-8")

    (src_dir / "page.html").write_text(
        "<!DOCTYPE html>\n"
        "<html>\n"
        "<head>\n"
        "  <link rel='stylesheet' href='a.css'>\n"
        "  <style>.inline-only { margin: 0; }</style>\n"
        "</head>\n"
        '<body><div class="only-in-a only-in-b inline-only">Page</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )
    (src_dir / "mixed.jinja2").write_text(
        "<!DOCTYPE html>\n"
        "<html>\n"
        "<head>\n"
        '  <link rel="stylesheet" href="a.css">\n'
        "  <link rel=\"stylesheet\" href=\"{{ url_for('static', filename='b.css') }}\">\n"
        "</head>\n"
        '<body><div class="only-in-b">Mixed</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )
    (src_dir / "child.jinja2").write_text(
        "{% extends 'base.jinja2' %}\n"
        '<link rel="stylesheet" href="a.css">\n'
        '<div class="only-in-b">Child</div>\n',
        encoding="utf-8",
    )
    (src_dir / "fragment.jsx").write_text(
        "export function Fragment() {\n"
        '  return <div className="only-in-b nowhere">Frag</div>;\n'
        "}\n",
        encoding="utf-8",
    )

    findings = ui_audit.audit_orphaned_classes_and_styles(proj)
    orphans = [f for f in findings if f["category"] == "orphaned_class"]

    page_orphans = [f for f in orphans if f["file"] == "src/page.html"]
    assert [f["class"] for f in page_orphans] == ["only-in-b"], (
        f"Expected only 'only-in-b' on src/page.html, got {page_orphans}"
    )
    assert (
        "not defined in any stylesheet linked by this page."
        in page_orphans[0]["message"]
    )

    assert not any(f["file"] == "src/mixed.jinja2" for f in orphans), (
        f"Expected interpolated Jinja page to fall back repo-wide, got {orphans}"
    )
    assert not any(f["file"] == "src/child.jinja2" for f in orphans), (
        f"Expected Jinja extends child to fall back repo-wide, got {orphans}"
    )

    frag_orphans = [f for f in orphans if f["file"] == "src/fragment.jsx"]
    assert [f["class"] for f in frag_orphans] == ["nowhere"], (
        f"Expected only 'nowhere' on src/fragment.jsx, got {frag_orphans}"
    )
    assert (
        "not defined in any stylesheet of the repository." in frag_orphans[0]["message"]
    )


def test_qpbs_ar_01_base_ref_filtering_symmetry_for_reduplicatives_classname_and_page_scope(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-AR-01] [Tier C - Integration] Base-ref filtering shares REDUPLICATIVE_ALLOWLIST, spaced CLASS_REF_PATTERN, and per-page stylesheet scope."""
    repo = tmp_path / "base_ref_web"
    _init_git_repo(repo)

    src_dir = repo / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "a.css").write_text(".in-a { color: green; }\n", encoding="utf-8")
    (src_dir / "b.css").write_text(".in-b { color: purple; }\n", encoding="utf-8")
    (src_dir / "view.js").write_text(
        "const banner = 'v1';\nel.className = 'old-orphan';\n",
        encoding="utf-8",
    )
    (src_dir / "page.html").write_text(
        "<!DOCTYPE html>\n"
        "<html>\n"
        '<head><link rel="stylesheet" href="a.css"></head>\n'
        '<body><div class="in-a in-b">Chạy song song ổn định</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )
    _commit_all(repo, "Base main with pre-existing orphans and reduplicative prose")

    subprocess.run(["git", "checkout", "-q", "-b", "feature"], cwd=repo, check=True)
    (src_dir / "view.js").write_text(
        "const banner = 'v2';\n"
        "el.className = 'old-orphan';\n"
        "el.className = 'new-orphan';\n",
        encoding="utf-8",
    )
    (src_dir / "page.html").write_text(
        "<!DOCTYPE html>\n"
        "<html>\n"
        '<head><link rel="stylesheet" href="a.css"></head>\n'
        '<body><!-- unrelated edit --><div class="in-a in-b">Chạy song song ổn định</div></body>\n'
        "</html>\n",
        encoding="utf-8",
    )
    _commit_all(repo, "Feature branch adds new-orphan and touches page.html")

    review = ui_audit.run_all_ui_reviews(repo_root=repo, base_ref="main")
    assert review["status"] == "FAIL", f"Expected FAIL for new-orphan, got {review}"

    orphans = [f for f in review["findings"] if f["category"] == "orphaned_class"]
    assert [(f["file"], f["class"]) for f in orphans] == [
        ("src/view.js", "new-orphan")
    ], f"Expected only new-orphan on src/view.js, got {orphans}"

    dups = [f for f in review["findings"] if f["category"] == "duplicate_text"]
    assert dups == [], f"Expected 0 duplicate_text findings for song song, got {dups}"


@pytest.mark.parametrize(
    "extra_args",
    [
        [],
        ["--"],
    ],
    ids=["empty-test-cmd", "bare-double-dash"],
)
def test_qpbs_fr_01_playwright_harness_rejects_empty_and_bare_separator(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    extra_args: list[str],
) -> None:
    """Scenario: [QPBS-FR-01] [Tier C - Integration] Reject empty --test-cmd and bare -- separator with SystemExit code 2."""
    argv = ["--cwd", str(tmp_path), "--test-cmd", *extra_args]
    with pytest.raises(SystemExit) as exc_info:
        pw_harness.main(argv)

    assert exc_info.value.code == 2
    err = capsys.readouterr().err
    assert "--test-cmd requires at least one command token" in err

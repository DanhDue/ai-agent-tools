"""TDD regression suite for v1.4.2 fixes: Observations #2318, #2317, and #2320."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest import mock

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
SYNC_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "sync-shared-contracts" / "resources" / "scripts"
)
QUALITY_SCRIPTS_DIR = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"

for _p in (SCRIPTS_DIR, REVIEW_SCRIPTS_DIR, SYNC_SCRIPTS_DIR, QUALITY_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import resume_context as rc_mod  # noqa: E402
import run_external_review as rer  # noqa: E402
import sync_contracts as sc  # noqa: E402
import verify_polyglot_registry as vpr  # noqa: E402


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test Runner")


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _scaffold_contracts(target_dir: Path, domain: str) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "api_contract.md").write_text(
        f"""# API Contract: {domain}

- **Domain**: `{domain}`
- **Version**: `1.4.0`

## 2. Authentication and Headers
| Header | Type | Required | Description |
|---|---|---|---|
| Authorization | String | Yes | Bearer token |

## 3. Endpoints Matrix
| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| GET | /api/v1/{domain}/albums/{{id}} | Authorization | Fetch album |
| POST | /api/v1/{domain}/albums/{{id}}/reorder | Authorization | Reorder album |

## 4. Payload Schemas
```json
{{
  "album_id": "alb_1",
  "track_order": ["trk_1"]
}}
```
""",
        encoding="utf-8",
    )
    (target_dir / "architecture_and_flow.md").write_text(
        f"# Architecture: {domain}\n\n1. **ValidateInput**: Check order.\n",
        encoding="utf-8",
    )
    (target_dir / "gaps_and_rfcs.md").write_text(
        f"# Ledger: {domain}\n\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        "| RFC-001 | Initial baseline | Hub | Approved | 1.0.0 | No |\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# 1. Observation #2318: Rust .rs & Cargo --test <stem> skipped live suites
# ---------------------------------------------------------------------------


def _build_rust_epic_repo(
    tmp_path: Path,
    *,
    hld_text: str,
    offline_xml_cases: list[str],
) -> tuple[Path, str]:
    repo = tmp_path / "rust_repo"
    _init_git_repo(repo, "main")
    (repo / "README.md").write_text("rust demo\n", encoding="utf-8")
    base = _commit_all(repo, "Initial commit")

    epic_dir = repo / ".devtool" / "epic" / "rust_demo"
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / "rust_demo.md").write_text(hld_text, encoding="utf-8")
    (epic_dir / "design.md").write_text("# Design\n", encoding="utf-8")
    (epic_dir / "task_01_rust.md").write_text(
        '---\nid: "task_01_rust"\nstatus: "done"\n---\n\n# Task 1\n',
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# Scenarios\n\n```gherkin\n"
        "Scenario: [RS-HP-01] Offline Rust HTTP scenario\n  Given offline fixture\n\n"
        "Scenario: [RS-LIVE-01] Cargo --test stem scenario\n  Given live token\n\n"
        "Scenario: [RS-LIVE-02] Cargo --test=stem/main.rs scenario\n  Given live token\n\n"
        "Scenario: [RS-LIVE-03] Cargo --test stem/mod.rs scenario\n  Given live token\n\n"
        "Scenario: [RS-LIVE-04] Direct .rs path scenario\n  Given live token\n"
        "```\n",
        encoding="utf-8",
    )

    (repo / "crates" / "api" / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "crates" / "api" / "tests" / "offline_http.rs").write_text(
        "// [RS-HP-01]\n#[test]\nfn test_rs_hp_01() {}\n",
        encoding="utf-8",
    )
    (repo / "crates" / "api" / "tests" / "live_provider.rs").write_text(
        "// [RS-LIVE-01]\n#[test]\nfn test_rs_live_01() {}\n",
        encoding="utf-8",
    )
    (repo / "tests" / "live_multi").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "live_multi" / "main.rs").write_text(
        "// [RS-LIVE-02]\n#[test]\nfn test_rs_live_02() {}\n",
        encoding="utf-8",
    )
    (repo / "tests" / "live_mod_target").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "live_mod_target" / "mod.rs").write_text(
        "// [RS-LIVE-03]\n#[test]\nfn test_rs_live_03() {}\n",
        encoding="utf-8",
    )
    (repo / "crates" / "api" / "tests" / "live_direct.rs").write_text(
        "// [RS-LIVE-04]\n#[test]\nfn test_rs_live_04() {}\n",
        encoding="utf-8",
    )

    cases_xml = "".join(
        f'<testcase name="{name}" classname="rust_suite"/>'
        for name in offline_xml_cases
    )
    (repo / "build").mkdir(parents=True, exist_ok=True)
    (repo / "build" / "offline.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuites><testsuite name="offline" tests="{len(offline_xml_cases)}">'
        f"{cases_xml}</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    _commit_all(repo, "Add Rust epic and tests")
    return repo, base


def test_2318_collect_facts_excludes_rust_live_rs_and_cargo_test_targets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#2318: Skipped live Rust commands exclude .rs files and Cargo --test / --test= targets."""
    monkeypatch.delenv("LIVE_API_TOKEN", raising=False)
    hld = (
        "# Rust Demo\n\n"
        "Integration test roots: crates/api tests\n\n"
        "Integration results: true -> build/offline.xml\n"
        "Integration results (live, needs: LIVE_API_TOKEN): "
        "cargo nextest run -p api --test live_provider --test=live_multi -> build/live1.xml\n"
        "Integration results (live, needs: LIVE_API_TOKEN): "
        "cargo test --test live_mod_target -- crates/api/tests/live_direct.rs -> build/live2.xml\n"
    )
    repo, base = _build_rust_epic_repo(
        tmp_path,
        hld_text=hld,
        offline_xml_cases=["test_rs_hp_01"],
    )

    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        audit_out, results_out = rer.collect_facts(repo, "rust_demo", base, hld, 30)
    finally:
        os.chdir(old_cwd)

    assert "PASS: audit_epic.py" in audit_out
    assert "SKIPPED (missing env: LIVE_API_TOKEN)" in results_out
    assert "--ids RS-HP-01 --results build/offline.xml" in results_out
    for skipped_id in ("RS-LIVE-01", "RS-LIVE-02", "RS-LIVE-03", "RS-LIVE-04"):
        assert skipped_id not in results_out


def test_2318_wildcard_cargo_test_star_does_not_mask_offline_rust_scenarios(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#2318: Wildcard `--test '*'` in a skipped live command never masks unexecuted offline .rs scenarios."""
    monkeypatch.delenv("LIVE_API_TOKEN", raising=False)
    hld = (
        "# Rust Demo\n\n"
        "Integration test roots: crates/api tests\n\n"
        "Integration results: true -> build/offline.xml\n"
        "Integration results (live, needs: LIVE_API_TOKEN): "
        "cargo test --test '*' -- --ignored -> build/live_all.xml\n"
    )
    repo, base = _build_rust_epic_repo(
        tmp_path,
        hld_text=hld,
        offline_xml_cases=["test_rs_hp_01"],
    )

    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with pytest.raises(rer.PreconditionFailedError) as exc_info:
            rer.collect_facts(repo, "rust_demo", base, hld, 30)
    finally:
        os.chdir(old_cwd)

    assert "check_bdd_traceability.py tests (results)" in str(exc_info.value)


# ---------------------------------------------------------------------------
# 2. Observation #2317: Per-file route + verb scan & brief domain auto-detect
# ---------------------------------------------------------------------------


def test_2317_cross_file_and_same_file_unrelated_route_fragments_rejected(
    tmp_path: Path,
) -> None:
    """#2317: Cross-file fragments and incompatible HTTP verbs must NOT report FOUND_IN_CODE."""
    (tmp_path / "lib" / "data").mkdir(parents=True)
    (tmp_path / "lib" / "presentation").mkdir(parents=True)

    # File A has /api/v1/albums and GET /api/v1/albums/$id (no reorder, no DELETE)
    (tmp_path / "lib" / "data" / "collections_gateway.dart").write_text(
        """
        class CollectionsGateway {
          Future<void> listAlbums() => dio.get('/api/v1/albums');
          Future<void> getAlbum(String id) => dio.get('/api/v1/albums/$id');
        }
        """,
        encoding="utf-8",
    )
    # File B has /api/v1/playlists/$playlistId/reorder
    (tmp_path / "lib" / "presentation" / "playlist_detail_bloc.dart").write_text(
        """
        class PlaylistDetailBloc {
          Future<void> reorder(String playlistId) =>
              dio.post('/api/v1/playlists/$playlistId/reorder');
        }
        """,
        encoding="utf-8",
    )
    # File C even combines both unrelated routes in one file
    (tmp_path / "lib" / "data" / "combined_gateway.dart").write_text(
        """
        class CombinedGateway {
          Future<void> fetchAlbums() => dio.get('/api/v1/albums');
          Future<void> reorderPlaylist(String id) => dio.post('/api/v1/playlists/$id/reorder');
          Future<void> removeComment(String cid) => dio.delete('/api/v1/comments/$cid');
        }
        """,
        encoding="utf-8",
    )

    endpoints = [
        "POST /api/v1/albums/{id}/reorder",
        "DELETE /api/v1/albums/{id}",
        "GET /api/v1/albums/{id}",
        "POST /api/v1/playlists/{id}/reorder",
    ]
    res = sc.scan_target_codebase(tmp_path, endpoints, [], [])
    assert res["POST /api/v1/albums/{id}/reorder"] == "MISSING_IN_CODE"
    assert res["DELETE /api/v1/albums/{id}"] == "MISSING_IN_CODE"
    assert res["GET /api/v1/albums/{id}"] == "FOUND_IN_CODE"
    assert res["POST /api/v1/playlists/{id}/reorder"] == "FOUND_IN_CODE"


def test_2317_polyglot_parameterized_routes_and_relative_baseurl_matched(
    tmp_path: Path,
) -> None:
    """#2317: Real parameterized client/server routes match across Dart, TS, Python, Rust, and constants."""
    src = tmp_path / "src"
    src.mkdir(parents=True)

    # Dart relative baseUrl (".../api/v1") with $id and ${...}
    (src / "albums_api.dart").write_text(
        """
        class AlbumsApi {
          Future<void> reorder(String id) => dio.post('/albums/$id/reorder');
          Future<void> patchMeta(String id) =>
              dio.patch('albums/${Uri.encodeComponent(id)}/metadata');
        }
        """,
        encoding="utf-8",
    )
    # TypeScript template literal with fetch method option
    (src / "tracks_client.ts").write_text(
        """
        export async function updateLyrics(trackId: string) {
          return fetch(`/api/v1/tracks/${encodeURIComponent(trackId)}/lyrics`, {
            method: "PUT",
          });
        }
        """,
        encoding="utf-8",
    )
    # Rust Axum :param route
    (src / "jobs_routes.rs").write_text(
        """
        pub fn router() -> Router {
            Router::new().route("/api/v1/jobs/:job_id/cancel", routing::post(cancel_job))
        }
        """,
        encoding="utf-8",
    )
    # Python FastAPI router prefix + sub-route in same file
    (src / "artists_router.py").write_text(
        """
        router = APIRouter(prefix="/api/v1/artists")

        @router.delete("/{artist_id}")
        async def remove_artist(artist_id: str) -> None:
            pass
        """,
        encoding="utf-8",
    )
    # Pure route constants file with zero HTTP verbs
    (src / "route_constants.kt").write_text(
        'const val QUEUE_REORDER_PATH = "/api/v1/queues/{queueId}/reorder"\n',
        encoding="utf-8",
    )

    endpoints = [
        "POST /api/v1/albums/{id}/reorder",
        "PATCH /api/v1/albums/{id}/metadata",
        "PUT /api/v1/tracks/{id}/lyrics",
        "POST /api/v1/jobs/{id}/cancel",
        "DELETE /api/v1/artists/{id}",
        "POST /api/v1/queues/{id}/reorder",
    ]
    res = sc.scan_target_codebase(tmp_path, endpoints, [], [])
    for ep in endpoints:
        assert res[ep] == "FOUND_IN_CODE", f"Expected FOUND_IN_CODE for {ep}"


def test_2317_brief_auto_detects_domain_from_symlink_and_configs(
    tmp_path: Path,
) -> None:
    """#2317: `sync_contracts.py brief` auto-detects domain without hardcoded lyrics-sync default."""
    # 1. Satellite symlink pointing to ../D3Nexus/shared-contracts/nexus (no lyrics-sync anywhere)
    hub_nexus = tmp_path / "D3Nexus" / "shared-contracts" / "nexus"
    _scaffold_contracts(hub_nexus, "nexus")

    sat = tmp_path / "nexus_app"
    sat.mkdir(parents=True)
    os.symlink(os.path.relpath(hub_nexus, sat), sat / "shared-contracts")

    sat_brief = sat / "brief.md"
    rc_sat = sc.main(["brief", "--repo-root", str(sat), "--output", str(sat_brief)])
    assert rc_sat == 0
    assert "# Contract Requirements Brief: nexus" in sat_brief.read_text(
        encoding="utf-8"
    )

    # 2. Multi-domain Hub disambiguated by single-domain .agents/contract_map.json
    hub_root = tmp_path / "D3Nexus"
    _scaffold_contracts(hub_root / "shared-contracts" / "lyrics-sync", "lyrics-sync")
    (hub_root / ".agents").mkdir(parents=True, exist_ok=True)
    (hub_root / ".agents" / "contract_map.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "main",
                "domains": {"nexus": {"paths": ["src/**"]}},
            }
        ),
        encoding="utf-8",
    )
    hub_brief = hub_root / "hub_brief.md"
    rc_hub = sc.main(
        ["brief", "--repo-root", str(hub_root), "--output", str(hub_brief)]
    )
    assert rc_hub == 0
    assert "# Contract Requirements Brief: nexus" in hub_brief.read_text(
        encoding="utf-8"
    )

    # 3. Explicit --domain overrides auto-detected domain
    explicit_brief = hub_root / "lyrics_brief.md"
    rc_exp = sc.main(
        [
            "brief",
            "--repo-root",
            str(hub_root),
            "--domain",
            "lyrics-sync",
            "--output",
            str(explicit_brief),
        ]
    )
    assert rc_exp == 0
    assert "# Contract Requirements Brief: lyrics-sync" in explicit_brief.read_text(
        encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# 3. Observation #2320: Tracked .vscode/settings.json in secondary worktrees
# ---------------------------------------------------------------------------


def test_2320_sync_window_title_skips_tracked_vscode_settings_in_secondary_worktree(
    tmp_path: Path,
) -> None:
    """#2320: Secondary git worktree skips mutating tracked .vscode/settings.json while primary updates."""
    repo = tmp_path / "nexus"
    _init_git_repo(repo, "main")
    (repo / ".gitignore").write_text(".devtool/\n.worktrees/\n", encoding="utf-8")
    (repo / ".vscode").mkdir(parents=True)
    tracked_settings = {"editor.formatOnSave": True}
    (repo / ".vscode" / "settings.json").write_text(
        json.dumps(tracked_settings, indent=2) + "\n", encoding="utf-8"
    )
    _commit_all(repo, "Track .vscode/settings.json")

    wt_dir = repo / ".worktrees" / "clean_epic"
    wt_dir.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", str(wt_dir), "-b", "epic/clean_epic", "main")
    assert (wt_dir / ".git").is_file()

    # Direct sync_window_title on secondary worktree + write_epic_state from primary
    rc_mod.sync_window_title(
        wt_dir,
        epic_slug="clean_epic",
        stage_override="Stage 3: Implementation",
        profile_override="trananh",
    )
    rc_mod.write_epic_state(
        repo,
        "clean_epic",
        decisions="- Keep worktree clean",
        status="Stage 3: Implementation",
        next_step="Run Gate 4",
        role="orchestrator",
    )

    # Secondary worktree tracked .vscode/settings.json MUST stay clean
    assert _git(wt_dir, "status", "--porcelain") == ""
    assert (
        json.loads((wt_dir / ".vscode" / "settings.json").read_text(encoding="utf-8"))
        == tracked_settings
    )

    # Primary repo checkout (.git is a directory) still updates window.title
    primary_data = json.loads(
        (repo / ".vscode" / "settings.json").read_text(encoding="utf-8")
    )
    assert "window.title" in primary_data


def test_2320_clean_tree_gates_tolerate_ide_title_diff_but_reject_substantive_edits(
    tmp_path: Path,
) -> None:
    """#2320: diff-check and mark_gate4_complete tolerate benign IDE title/bar-color edits only."""
    repo = tmp_path / "D3Nexus"
    _init_git_repo(repo, "develop")
    _scaffold_contracts(repo / "shared-contracts" / "nexus", "nexus")
    (repo / ".gitignore").write_text("build/\n.devtool/state/\n", encoding="utf-8")
    (repo / ".agents").mkdir(parents=True)
    (repo / ".agents" / "contract_map.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "base_ref": "develop",
                "domains": {"nexus": {"paths": ["src/**"]}},
                "waivers": [],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (repo / ".vscode").mkdir(parents=True)
    (repo / ".vscode" / "settings.json").write_text(
        json.dumps({"editor.formatOnSave": True}, indent=2) + "\n",
        encoding="utf-8",
    )
    base_sha = _commit_all(repo, "Initial baseline with tracked settings.json")

    # Seed a valid PASS epic gate4_receipt.json at HEAD
    code_tree_sha = vpr.compute_code_tree_fingerprint(repo, base_sha)
    receipt_file = repo / "build" / "quality" / "gate4_receipt.json"
    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    receipt_file.write_text(
        json.dumps(
            {
                "status": "PASS",
                "profile": "epic",
                "repository_sha": base_sha,
                "verified_code_sha": base_sha,
                "code_tree_sha": code_tree_sha,
                "base_ref": "develop",
                "base_sha": base_sha,
                "merge_base_sha": base_sha,
                "gate4_complete": False,
                "timestamp": 1.0,
            }
        ),
        encoding="utf-8",
    )

    # 1. Mutate primary repo .vscode/settings.json via sync_window_title (adds window.title + 8 bar colors)
    rc_mod.sync_window_title(
        repo,
        epic_slug="demo_epic",
        stage_override="Gate 4",
        profile_override="trananh",
    )
    assert ".vscode/settings.json" in _git(repo, "status", "--porcelain")

    # sync_contracts.py diff-check (without --allow-dirty) tolerates benign IDE title/color diff
    out_buf = io.StringIO()
    with mock.patch("sys.stdout", out_buf):
        diff_rc = sc.main(["diff-check", "--repo-root", str(repo), "--json"])
    assert diff_rc == 0, out_buf.getvalue()
    assert json.loads(out_buf.getvalue())["status"] == "PASS"

    # verify_polyglot_registry.py mark_gate4_complete_on_receipt tolerates benign IDE title/color diff
    gate4_res = vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")
    assert gate4_res["status"] == "PASS", gate4_res

    # 2. Substantive edit to .vscode/settings.json MUST still fail closed in both gates!
    substantive = json.loads(
        (repo / ".vscode" / "settings.json").read_text(encoding="utf-8")
    )
    substantive["python.analysis.typeCheckingMode"] = "off"
    (repo / ".vscode" / "settings.json").write_text(
        json.dumps(substantive, indent=2) + "\n",
        encoding="utf-8",
    )

    out_buf_bad = io.StringIO()
    with mock.patch("sys.stdout", out_buf_bad):
        diff_bad_rc = sc.main(["diff-check", "--repo-root", str(repo), "--json"])
    assert diff_bad_rc == 2
    assert json.loads(out_buf_bad.getvalue())["status"] == "BLOCKED"

    gate4_bad = vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")
    assert gate4_bad["status"] == "FAIL"
    assert "dirty_working_tree" in gate4_bad["reason"]


def test_2318_shared_scenario_across_offline_and_skipped_live_rs_stays_required(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#2318: A scenario mentioned in BOTH offline .rs and skipped live .rs is NOT excluded from --ids."""
    monkeypatch.delenv("LIVE_API_TOKEN", raising=False)
    hld = (
        "# Rust Demo\n\n"
        "Integration test roots: crates/api tests\n\n"
        "Integration results: true -> build/offline.xml\n"
        "Integration results (live, needs: LIVE_API_TOKEN): "
        "cargo nextest run -p api --test live_provider --test=live_multi -> build/live1.xml\n"
        "Integration results (live, needs: LIVE_API_TOKEN): "
        "cargo test --test live_mod_target -- crates/api/tests/live_direct.rs -> build/live2.xml\n"
    )
    repo, base = _build_rust_epic_repo(
        tmp_path,
        hld_text=hld,
        offline_xml_cases=[],  # RS-HP-01 missing from offline.xml!
    )
    # Also reference RS-HP-01 inside skipped live_provider.rs
    live_rs = repo / "crates" / "api" / "tests" / "live_provider.rs"
    live_rs.write_text(
        live_rs.read_text(encoding="utf-8") + "\n// Also touches [RS-HP-01]\n",
        encoding="utf-8",
    )
    _commit_all(repo, "Reference RS-HP-01 in live_provider.rs too")

    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with pytest.raises(rer.PreconditionFailedError) as exc_info:
            rer.collect_facts(repo, "rust_demo", base, hld, 30)
    finally:
        os.chdir(old_cwd)
    assert "check_bdd_traceability.py tests (results)" in str(exc_info.value)


def test_2317_ambiguous_multi_domain_hub_and_brainstorming_guidance(
    tmp_path: Path,
) -> None:
    """#2317: Ambiguous multi-domain Hub errors without --domain; contract_sync.json auto-detects; SKILL.md warns."""
    hub_root = tmp_path / "HubMulti"
    _scaffold_contracts(hub_root / "shared-contracts" / "lyrics-sync", "lyrics-sync")
    _scaffold_contracts(hub_root / "shared-contracts" / "nexus", "nexus")

    err_buf = io.StringIO()
    with mock.patch("sys.stderr", err_buf):
        rc_ambig = sc.main(["brief", "--repo-root", str(hub_root)])
    assert rc_ambig == 1
    assert "Multiple contract domains found" in err_buf.getvalue()

    # Single-domain .agents/contract_sync.json disambiguates when contract_map.json is absent
    (hub_root / ".agents").mkdir(parents=True, exist_ok=True)
    (hub_root / ".agents" / "contract_sync.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "mode": "hub",
                "domains": {"nexus": {"snapshot_id": "sha256:abc"}},
            }
        ),
        encoding="utf-8",
    )
    out_brief = hub_root / "sync_disambiguated.md"
    rc_sync = sc.main(
        ["brief", "--repo-root", str(hub_root), "--output", str(out_brief)]
    )
    assert rc_sync == 0
    assert "# Contract Requirements Brief: nexus" in out_brief.read_text(
        encoding="utf-8"
    )

    skill_md = (REPO_ROOT / "skills" / "dev-brainstorming" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "Added Endpoints" in skill_md
    assert "FOUND_IN_CODE" in skill_md


def test_2320_untracked_worktree_settings_preserved_and_gate4_clean(
    tmp_path: Path,
) -> None:
    """#2320: Secondary worktree with untracked .vscode/settings.json still writes title and passes Gate 4 clean check."""
    repo = tmp_path / "nexus"
    _init_git_repo(repo, "main")
    (repo / "README.md").write_text("nexus\n", encoding="utf-8")
    _commit_all(repo, "Initial commit without tracked .vscode/settings.json")

    wt_dir = repo / ".worktrees" / "untracked_wt"
    wt_dir.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-q", str(wt_dir), "-b", "epic/untracked_wt", "main")

    rc_mod.sync_window_title(
        wt_dir,
        epic_slug="untracked_wt",
        stage_override="Stage 3",
        profile_override="trananh",
    )
    wt_settings_file = wt_dir / ".vscode" / "settings.json"
    assert wt_settings_file.is_file()
    wt_data = json.loads(wt_settings_file.read_text(encoding="utf-8"))
    assert "window.title" in wt_data
    assert "workbench.colorCustomizations" in wt_data

    is_clean, dirty_paths = vpr._check_clean_working_tree(wt_dir)
    assert is_clean is True, dirty_paths

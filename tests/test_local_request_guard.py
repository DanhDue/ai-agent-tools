"""Each local dashboard answers its own page and programs of the user, and no other web page.

Both servers listen on 127.0.0.1 without a login, and some of their requests start programs. A page of
any web site can send requests to 127.0.0.1, so the server has to tell its own page from the others.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "scripts", ROOT / "skills/check-tasks/resources/scripts"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import agy_quota  # noqa: E402
import tasks_server  # noqa: E402

# Each request reaches the handler, which refuses the profile name with 400 and starts nothing.
PROBES = {
    "tasks": ("POST", "/api/launch/cli", {"worktree": "/x", "profile": "bad;name"}),
    "quota": ("GET", "/api/open-cli?profile=bad%3Bname", None),
}
HANDLERS = {
    "tasks": tasks_server.TasksHandler,
    "quota": agy_quota.QuotaDashboardHandler,
}


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    workspace_root = Path("/nonexistent")


@pytest.fixture(params=sorted(HANDLERS))
def server(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[str, int, list[Any]]]:
    """One of the servers on a free port, and the list of programs that it tried to start."""
    started: list[Any] = []

    def refuse(cmd: Any, *_args: Any, **_kwargs: Any) -> None:
        started.append(cmd)
        raise OSError("no program starts in this test")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(agy_quota, "_check_and_schedule_hot_reload", lambda _s: None)
    with _Server(("127.0.0.1", 0), HANDLERS[request.param]) as running:
        thread = threading.Thread(target=running.serve_forever, daemon=True)
        thread.start()
        yield request.param, running.server_address[1], started
        running.shutdown()
        thread.join(5)


def _ask(
    port: int,
    method: str,
    path: str,
    body: object = None,
    host: str | None = None,
    **headers: str,
) -> tuple[int, dict[str, str]]:
    """Send one request with exactly these headers; `Sec_Fetch_Site` stands for `Sec-Fetch-Site`."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    connection.putheader("Host", host or f"127.0.0.1:{port}")
    for name, value in headers.items():
        connection.putheader(name.replace("_", "-"), value)
    data = json.dumps(body).encode() if body is not None else b""
    if data:
        connection.putheader("Content-Type", "text/plain")
        connection.putheader("Content-Length", str(len(data)))
    connection.endheaders(data)
    answer = connection.getresponse()
    answer.read()
    connection.close()
    return answer.status, {k.lower(): v for k, v in answer.getheaders()}


FOREIGN = {
    "web-site": {"Origin": "https://site.example"},
    "web-site-over-http": {"Origin": "http://site.example"},
    "page-without-origin": {"Origin": "null"},
    "look-alike-name": {"Origin": "http://127.0.0.1.site.example:8766"},
    "other-local-page": {"Origin": "http://127.0.0.1:3000"},
    "local-page-on-a-port-of-the-other-dashboard": {"Origin": "http://127.0.0.1:8765"},
    "local-page-on-the-next-port": {"Origin": "http://localhost:8767"},
    "other-scheme": {"Origin": "https://127.0.0.1:8766"},
    "broken-origin": {"Origin": "http://127.0.0.1:port"},
    "image-of-a-web-site": {"Sec_Fetch_Site": "cross-site"},
    "image-of-an-other-local-page": {"Sec_Fetch_Site": "same-site"},
}


@pytest.mark.parametrize("headers", FOREIGN.values(), ids=FOREIGN)
def test_a_request_of_a_foreign_page_is_refused(
    headers: dict[str, str], server: tuple[str, int, list[Any]]
) -> None:
    """403 before the handler runs, and no header that lets the page read the answer."""
    name, port, started = server
    method, path, body = PROBES[name]

    status, answer = _ask(port, method, path, body, **headers)

    assert status == 403
    assert "access-control-allow-origin" not in answer
    assert started == []


@pytest.mark.parametrize("path", ["/", "/api/status"])
@pytest.mark.parametrize(
    "host", ["site.example", "site.example:8766", "127.0.0.1.site.example"]
)
def test_a_name_that_only_points_to_this_machine_is_refused(
    host: str, path: str, server: tuple[str, int, list[Any]]
) -> None:
    """A web site can let its own name point to 127.0.0.1; the browser then counts it as the same page."""
    _, port, _ = server
    assert _ask(port, "GET", path, host=host)[0] == 403


def test_the_own_page_and_programs_are_answered(
    server: tuple[str, int, list[Any]],
) -> None:
    """The handler runs (it refuses the invented profile name with 400), on any port and under each name of this machine."""
    name, port, started = server
    method, path, body = PROBES[name]
    for host in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"):
        for caller, headers in {
            "program": {},
            "own page": {"Origin": f"http://{host}", "Sec_Fetch_Site": "same-origin"},
            "own page by GET": {"Sec_Fetch_Site": "same-origin"},
            "address typed by the user": {"Sec_Fetch_Site": "none"},
        }.items():
            status, answer = _ask(port, method, path, body, host=host, **headers)
            assert status == 400, (host, caller)
            assert "access-control-allow-origin" not in answer, (host, caller)
    assert started == []


def test_a_page_under_an_other_name_of_this_machine_is_refused(
    server: tuple[str, int, list[Any]],
) -> None:
    """An other program can serve `[::1]` on the same port; its page is not the page of the dashboard."""
    name, port, _ = server
    method, path, body = PROBES[name]
    for other in (f"http://[::1]:{port}", f"http://localhost:{port}"):
        assert _ask(port, method, path, body, Origin=other)[0] == 403


def test_the_question_before_a_request_allows_nothing(
    server: tuple[str, int, list[Any]],
) -> None:
    """A browser asks with `OPTIONS` before a foreign page may send JSON; the answer never allows it."""
    _, port, _ = server
    for headers in (
        {"Origin": "https://site.example"},
        {"Origin": f"http://127.0.0.1:{port}"},
        {},
    ):
        status, answer = _ask(port, "OPTIONS", "/api/status", **headers)
        assert status >= 400
        assert not [name for name in answer if name.startswith("access-control-")]


def test_a_link_from_a_web_site_still_opens_the_page(
    server: tuple[str, int, list[Any]],
) -> None:
    """The page itself starts nothing, so a link to it works; `HEAD` stands for it here."""
    name, port, _ = server
    if name == "tasks":
        status, _ = _ask(port, "GET", "/nothing-here", Sec_Fetch_Site="cross-site")
        assert status == 404
    else:
        assert _ask(port, "HEAD", "/", Sec_Fetch_Site="cross-site")[0] == 200


@pytest.mark.parametrize(
    ("tasks_server_note", "tasks_port"),
    [
        ('{"port": 8771}', 8771),
        (None, 8766),
        ("no json", 8766),
        ("[8771]", 8766),
        ('{"port": "8771; script-src *"}', 8766),
    ],
    ids=["running", "not-running", "broken", "no-object", "no-number"],
)
def test_only_the_tasks_page_shows_a_dashboard_in_a_frame(
    tasks_server_note: str | None,
    tasks_port: int,
    server: tuple[str, int, list[Any]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A click in a hidden frame would come from the own page, so an other local page may not show one either."""
    note = tmp_path / "meta.json"
    if tasks_server_note is not None:
        note.write_text(tasks_server_note)
    monkeypatch.setattr(agy_quota, "TASKS_SERVER_META", note)
    name, port, _ = server
    allowed = {
        "tasks": "'none'",
        "quota": f"http://localhost:{tasks_port} http://127.0.0.1:{tasks_port}",
    }
    for method, path in (("GET", "/api/open-cli?profile=bad%3Bname"), ("HEAD", "/")):
        _, answer = _ask(port, method, path)
        rule = answer["content-security-policy"]
        assert rule == f"frame-ancestors {allowed[name]}"


def test_the_quota_server_reads_the_port_where_the_tasks_server_writes_it() -> None:
    written = tasks_server.pid_meta_path()
    assert agy_quota.TASKS_SERVER_META == written
    assert agy_quota.TASKS_SERVER_PORT == tasks_server.DEFAULT_PORT


HOSTILE_PATHS = [
    "~/plain/repo",
    "~/two words",
    "~/x; touch RAN; true",
    "~/x && touch RAN",
    "~/$(touch RAN)",
    "~/`touch RAN`",
    "~/it's; touch RAN; '",
    '~/a"; touch RAN; "',
    '~/a\\"; touch RAN; \\"',
    "/abs/x; touch RAN",
    "/abs/$(touch RAN)",
]


@pytest.mark.parametrize("path", HOSTILE_PATHS)
def test_a_path_stays_one_word_of_the_shell(path: str, tmp_path: Path) -> None:
    """zsh reads the quoted path as one word, with `~/` as the home folder, and runs nothing inside it."""
    zsh = shutil.which("zsh")
    if zsh is None:
        pytest.skip("zsh is not installed")
    assert zsh is not None
    home = tmp_path / "home"
    home.mkdir()

    done = subprocess.run(
        [zsh, "-f", "-c", f"printf '%s\\n' {tasks_server.quote_path_for_zsh(path)}"],
        cwd=tmp_path,
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=True,
    )

    expected = f"{home}/{path[2:]}" if path.startswith("~/") else path
    assert done.stdout == expected + "\n"
    assert list(tmp_path.iterdir()) == [home]


@pytest.mark.parametrize("path", HOSTILE_PATHS)
def test_terminal_gets_the_command_unchanged(path: str) -> None:
    """AppleScript reads the text for Terminal as one string: no character of the path ends it."""
    if shutil.which("osascript") is None:
        pytest.skip("osascript is not installed")
    program, flag, script = tasks_server.build_cli_launch_command(path, "invented")
    order = 'tell application "Terminal" to do script '
    assert script.startswith(order)

    done = subprocess.run(
        [program, flag, "return " + script.removeprefix(order)],
        capture_output=True,
        text=True,
        check=True,
    )

    quoted = tasks_server.quote_path_for_zsh(path)
    assert done.stdout == f"cd {quoted} && invented-cli\n"


@pytest.mark.parametrize("action", ["cli", "ide"])
@pytest.mark.parametrize(
    "worktree",
    [
        "",
        "--option=/x",
        "relative/x",
        "~",
        "~other/x",
        "/x\ntouch RAN",
        "/x\x03touch RAN\r",
        "/x\x7f",
        "/x\x85touch RAN",
        "/x\x9b",
        "/x\u2028touch RAN",
        "/x\u2029touch RAN",
        5,
        None,
    ],
)
@pytest.mark.parametrize("server", ["tasks"], indirect=True)
def test_a_worktree_that_is_no_plain_path_starts_nothing(
    worktree: object, action: str, server: tuple[str, int, list[Any]]
) -> None:
    """Terminal takes control characters as key strokes, and a word without `/` in front can be an option."""
    _, port, started = server
    body = {"worktree": worktree, "profile": "invented"}
    assert _ask(port, "POST", f"/api/launch/{action}", body)[0] == 400
    assert started == []


@pytest.mark.parametrize("action", ["cli", "ide"])
@pytest.mark.parametrize("server", ["tasks"], indirect=True)
def test_a_profile_name_with_a_line_break_starts_nothing(
    action: str, server: tuple[str, int, list[Any]]
) -> None:
    _, port, started = server
    body = {"worktree": "/x", "profile": "invented\n"}
    assert _ask(port, "POST", f"/api/launch/{action}", body)[0] == 400
    assert started == []

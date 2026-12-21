"""Playwright test runner harness with webServer lifecycle and watchdog verification.

Supports launching development or preview web servers, awaiting healthcheck availability,
executing headless Playwright test suites, and guaranteeing clean server teardown.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request


def is_port_available(host: str, port: int) -> bool:
    """Return True if no listener accepts connections on (host, port) and a TCP socket can bind it."""
    if port <= 0 or port > 65535:
        return False
    try:
        with socket.create_connection((host, port), timeout=0.15):
            return False
    except OSError:
        pass

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False

    family, socktype, proto, _canonname, sockaddr = infos[0]
    try:
        with socket.socket(family, socktype, proto) as sock:
            sock.bind(sockaddr)
            return True
    except OSError:
        return False


def resolve_worktree_port(
    worktree_id: str | None = None,
    *,
    host: str = "127.0.0.1",
    base_port: int = 20000,
    span: int = 10000,
) -> int:
    """Hash worktree_id (or D3NEXUS_WORKTREE_ID) into base_port + (offset % span) and probe forward until free."""
    if span <= 0:
        raise ValueError("span must be positive")
    raw_id = (
        worktree_id
        if worktree_id is not None
        else os.environ.get("D3NEXUS_WORKTREE_ID", "")
    ).strip()
    if raw_id:
        try:
            offset = int(raw_id, 16)
        except ValueError:
            offset = int(
                hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:8],
                16,
            )
    else:
        offset = int(
            hashlib.sha256(str(Path.cwd().resolve()).encode("utf-8")).hexdigest()[:8],
            16,
        )

    start_idx = offset % span
    for step in range(span):
        candidate = base_port + ((start_idx + step) % span)
        if is_port_available(host, candidate):
            return candidate
    raise RuntimeError(
        f"No available TCP port found on {host} in range [{base_port}, {base_port + span - 1}]"
    )


def wait_for_port(
    host: str,
    port: int,
    timeout: float = 15.0,
    *,
    abort_check: Callable[[], bool] | None = None,
) -> bool:
    """Poll until a TCP port is open or timeout expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if abort_check is not None and abort_check():
            return False
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return not (abort_check is not None and abort_check())
        except (OSError, ConnectionRefusedError):
            time.sleep(0.2)
    return False


def wait_for_http(
    url: str,
    timeout: float = 15.0,
    *,
    abort_check: Callable[[], bool] | None = None,
) -> bool:
    """Poll until an HTTP URL returns status < 400 or timeout expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if abort_check is not None and abort_check():
            return False
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Playwright-Harness-Healthcheck"}
            )
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                if resp.status < 400:
                    return not (abort_check is not None and abort_check())
        except (urllib.error.URLError, OSError):
            time.sleep(0.2)
    return False


def _extract_explicit_endpoint(
    healthcheck_url: str | None,
    healthcheck_port: int | None,
    healthcheck_host: str,
) -> tuple[str, int | None]:
    if healthcheck_url:
        parsed = urllib.parse.urlparse(healthcheck_url)
        host = parsed.hostname or healthcheck_host
        try:
            port = parsed.port
        except ValueError:
            port = None
        if port is not None:
            return host, port
    if healthcheck_port is not None:
        return healthcheck_host, healthcheck_port
    return healthcheck_host, None


def run_playwright_suite(
    test_command: list[str],
    cwd: Path | str,
    web_server_command: list[str] | None = None,
    healthcheck_url: str | None = None,
    healthcheck_port: int | None = None,
    healthcheck_host: str = "127.0.0.1",
    timeout: float = 20.0,
    *,
    auto_worktree_port: bool = False,
    worktree_id: str | None = None,
) -> dict[str, Any]:
    """Execute Playwright test suite with webServer lifecycle management."""
    working_dir = Path(cwd).resolve()
    server_proc: subprocess.Popen[str] | None = None
    start_time = time.time()

    uses_port_placeholder = (
        any("{port}" in arg for arg in test_command)
        or (
            web_server_command is not None
            and any("{port}" in arg for arg in web_server_command)
        )
        or (healthcheck_url is not None and "{port}" in healthcheck_url)
    )

    resolved_port: int | None = None
    child_env: dict[str, str] | None = None
    effective_test_command = list(test_command)
    effective_web_server_command = (
        list(web_server_command) if web_server_command is not None else None
    )
    effective_healthcheck_url = healthcheck_url
    effective_healthcheck_port = healthcheck_port

    if uses_port_placeholder or auto_worktree_port:
        resolved_port = resolve_worktree_port(worktree_id, host=healthcheck_host)
        port_str = str(resolved_port)
        effective_test_command = [
            arg.replace("{port}", port_str) for arg in effective_test_command
        ]
        if effective_web_server_command is not None:
            effective_web_server_command = [
                arg.replace("{port}", port_str) for arg in effective_web_server_command
            ]
        if effective_healthcheck_url is not None:
            effective_healthcheck_url = effective_healthcheck_url.replace(
                "{port}", port_str
            )
        if (
            effective_healthcheck_port is None
            and effective_healthcheck_url is None
            and effective_web_server_command
        ):
            effective_healthcheck_port = resolved_port

        child_env = dict(os.environ)
        child_env["D3NEXUS_PLAYWRIGHT_PORT"] = port_str
        child_env["PORT"] = port_str

    try:
        # 1. Start webServer if configured
        if effective_web_server_command:
            probe_host, probe_port = _extract_explicit_endpoint(
                effective_healthcheck_url,
                effective_healthcheck_port,
                healthcheck_host,
            )
            if probe_port is not None and not is_port_available(probe_host, probe_port):
                res_occupied: dict[str, Any] = {
                    "status": "BLOCKED",
                    "returncode": 1,
                    "error": (
                        f"Port {probe_host}:{probe_port} is already occupied by an existing host listener "
                        f"before launching webServer."
                    ),
                    "duration": round(time.time() - start_time, 3),
                }
                if resolved_port is not None:
                    res_occupied["port"] = resolved_port
                return res_occupied

            server_proc = subprocess.Popen(
                effective_web_server_command,
                cwd=str(working_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=child_env,
                text=True,
            )

            def _server_exited() -> bool:
                return server_proc is not None and server_proc.poll() is not None

            # Await healthcheck port or URL while verifying server_proc stays alive
            healthy = False
            if effective_healthcheck_url:
                healthy = wait_for_http(
                    effective_healthcheck_url,
                    timeout=timeout,
                    abort_check=_server_exited,
                )
            elif effective_healthcheck_port:
                healthy = wait_for_port(
                    healthcheck_host,
                    effective_healthcheck_port,
                    timeout=timeout,
                    abort_check=_server_exited,
                )
            else:
                # Default quick stabilization delay if no healthcheck specified
                time.sleep(1.0)
                healthy = server_proc.poll() is None

            if healthy and server_proc.poll() is not None:
                healthy = False

            if not healthy:
                stderr = ""
                if server_proc:
                    try:
                        _stdout, stderr = server_proc.communicate(timeout=2.0)
                    except (subprocess.TimeoutExpired, OSError):
                        pass
                res_blocked: dict[str, Any] = {
                    "status": "BLOCKED",
                    "returncode": 1,
                    "error": (
                        f"webServer failed healthcheck on "
                        f"{effective_healthcheck_url or effective_healthcheck_port}. Stderr: {stderr}"
                    ),
                    "duration": round(time.time() - start_time, 3),
                }
                if resolved_port is not None:
                    res_blocked["port"] = resolved_port
                return res_blocked

        # 2. Run Playwright test suite
        test_proc = subprocess.run(
            effective_test_command,
            cwd=str(working_dir),
            capture_output=True,
            env=child_env,
            text=True,
            check=False,
        )
        duration = round(time.time() - start_time, 3)

        result: dict[str, Any] = {
            "status": "PASS" if test_proc.returncode == 0 else "FAIL",
            "returncode": test_proc.returncode,
            "stdout": test_proc.stdout,
            "stderr": test_proc.stderr,
            "duration": duration,
        }
        if resolved_port is not None:
            result["port"] = resolved_port
        return result

    finally:
        # 3. Clean teardown of webServer process
        if server_proc is not None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                server_proc.kill()
                server_proc.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Playwright harness with webServer lifecycle."
    )
    parser.add_argument(
        "--test-cmd",
        nargs=argparse.REMAINDER,
        required=True,
        help="Test execution command",
    )
    parser.add_argument(
        "--web-server-cmd", nargs="*", default=None, help="WebServer start command"
    )
    parser.add_argument(
        "--healthcheck-url", default=None, help="URL to wait for before running tests"
    )
    parser.add_argument(
        "--healthcheck-port", type=int, default=None, help="TCP port to wait for"
    )
    parser.add_argument("--cwd", default=".", help="Working directory")
    parser.add_argument(
        "--auto-worktree-port",
        action="store_true",
        help="Resolve a collision-free deterministic worktree port and export PORT / D3NEXUS_PLAYWRIGHT_PORT",
    )

    args = parser.parse_args(argv)
    test_cmd = list(args.test_cmd or [])
    if test_cmd and test_cmd[0] == "--":
        test_cmd = test_cmd[1:]
    if not test_cmd:
        parser.error("--test-cmd requires at least one command token")
    res = run_playwright_suite(
        test_command=test_cmd,
        cwd=args.cwd,
        web_server_command=args.web_server_cmd,
        healthcheck_url=args.healthcheck_url,
        healthcheck_port=args.healthcheck_port,
        auto_worktree_port=bool(args.auto_worktree_port),
    )
    print(f"Harness result: {res['status']} in {res['duration']}s")
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    import sys

    sys.exit(main())

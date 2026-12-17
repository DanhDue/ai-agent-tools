#!/usr/bin/env python3
"""Host hypervisor, Docker Desktop, and container VM process safety guards (#2267)."""

from __future__ import annotations

from collections.abc import Callable
import re
import subprocess

PROTECTED_HOST_OR_VM_SUBSTRINGS: tuple[str, ...] = (
    "com.docker.",
    "docker desktop",
    "docker.raw",
    "com.apple.virtualization",
    "virtualization.framework",
    "qemu-system",
    "colima",
    "orbstack",
    "containerd",
    "vpnkit",
)

XCODE_CLI_WORKER_BINS: frozenset[str] = frozenset(
    {"swift-frontend", "swiftc", "clang", "clang++", "xcodebuild", "sourcekit-lsp"}
)

_XCODE_CLI_PATH_MARKERS: tuple[str, ...] = (
    "/contents/developer/toolchains/",
    "/contents/developer/usr/bin/",
)

_LIMA_TOKEN_RE = re.compile(r"(?:^|[/\s_-])lima(?:ctl|agent|d)?(?:\b|$)", re.IGNORECASE)


def is_xcode_cli_toolchain_worker(comm: str, args: str = "") -> bool:
    """Return True when a process under `/Applications/Xcode*.app/` is a CLI compiler/LSP worker.

    Carves out ephemeral CLI toolchain binaries (`swift-frontend`, `swiftc`, `clang`,
    `clang++`, `xcodebuild`, `sourcekit-lsp`) under `Contents/Developer/{Toolchains,usr/bin}/`
    while keeping `Xcode.app` GUI (`Contents/MacOS/Xcode`) and `Simulator.app`
    (`Contents/Developer/Applications/Simulator.app`) 100% Protected.
    """
    comm_stripped = comm.strip()
    args_first = args.strip().split(None, 1)[0] if args.strip() else ""
    base = comm_stripped.rsplit("/", 1)[-1].lower()
    if base not in XCODE_CLI_WORKER_BINS:
        alt_base = args_first.rsplit("/", 1)[-1].lower()
        if alt_base not in XCODE_CLI_WORKER_BINS:
            return False
    combined_lower = f"{comm_stripped} {args_first}".lower()
    if "/contents/developer/applications/" in combined_lower:
        return False
    if "/applications/xcode" not in combined_lower:
        return False
    return any(marker in combined_lower for marker in _XCODE_CLI_PATH_MARKERS)


def is_protected_host_or_vm_process(command_line: str) -> bool:
    """Return True when `command_line` belongs to a host hypervisor, VM, or Docker daemon."""
    if not command_line:
        return False
    lowered = command_line.lower()
    if any(marker in lowered for marker in PROTECTED_HOST_OR_VM_SUBSTRINGS):
        return True
    return bool(_LIMA_TOKEN_RE.search(command_line))


def read_pid_command(pid: int) -> str:
    """Best-effort lookup of the full command line for `pid` via `ps`."""
    if pid <= 0:
        return ""
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def is_protected_pid(
    pid: int, *, ps_lookup: Callable[[int], str] | None = None
) -> bool:
    """Return True when `pid` is PID <= 1 or a protected host/VM/Docker process."""
    if pid <= 1:
        return True
    lookup = ps_lookup if ps_lookup is not None else read_pid_command
    return is_protected_host_or_vm_process(lookup(pid))

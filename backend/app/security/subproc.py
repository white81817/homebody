"""Helpers for running external tools (ffmpeg, ffprobe, Blender) on untrusted input."""

from __future__ import annotations

import ctypes
import os
import stat
import sys
from pathlib import Path


def protect_parent() -> None:
    """Set before launching a tool. A clean env alone cannot protect /proc/PID/environ.

    Linux: leave the API non-dumpable for its lifetime, including concurrent jobs.
    A privileged child with CAP_SYS_PTRACE would bypass this. Run unprivileged.
    macOS: the per-child Seatbelt policy restricts other-process inspection.
    """
    if sys.platform == "linux":
        prctl = ctypes.CDLL(None, use_errno=True).prctl
        if prctl(4, 0, 0, 0, 0) != 0 or prctl(3, 0, 0, 0, 0) != 0:  # PR_SET/GET_DUMPABLE
            raise RuntimeError("Unable to protect API process")


def read_output(path: Path, limit: int) -> bytes | None:
    """Open once without following links. Validate and bound reads on the same fd."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= limit:
                return None
            with os.fdopen(fd, "rb", closefd=False) as stream:
                data = stream.read(info.st_size + 1)
            return data if len(data) == info.st_size else None
        finally:
            os.close(fd)
    except OSError:
        return None


def with_limits(cmd: list[str], cpu_s: int, max_file_bytes: int, label: str = "tool") -> list[str]:
    """Apply RLIMIT_CPU / RLIMIT_FSIZE via the shell (preexec_fn is unsafe from worker threads)."""
    blocks = max(1, max_file_bytes // 512)  # POSIX sh: 512-byte blocks (bash non-POSIX: 1024 → laxer)
    return ["/bin/sh", "-c", f'ulimit -t {cpu_s} && ulimit -f {blocks} && exec "$@"', label, *cmd]


def scrubbed_env(tmp: str) -> dict[str, str]:
    """No inherited variables: API keys, payment secrets and data keys never reach the child."""
    protect_parent()
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": tmp,
        "TMPDIR": tmp,
        "LANG": "C.UTF-8",
    }

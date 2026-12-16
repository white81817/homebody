"""Helpers for running external tools (ffmpeg, ffprobe, Blender) on untrusted input."""

from __future__ import annotations


def with_limits(cmd: list[str], cpu_s: int, max_file_bytes: int, label: str = "tool") -> list[str]:
    """Apply RLIMIT_CPU / RLIMIT_FSIZE via the shell (preexec_fn is unsafe from worker threads)."""
    blocks = max(1, max_file_bytes // 512)  # POSIX sh: 512-byte blocks (bash non-POSIX: 1024 → laxer)
    return ["/bin/sh", "-c", f'ulimit -t {cpu_s} && ulimit -f {blocks} && exec "$@"', label, *cmd]


def scrubbed_env(tmp: str) -> dict[str, str]:
    """No inherited variables: API keys, payment secrets and data keys never reach the child."""
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin",
        "HOME": tmp,
        "TMPDIR": tmp,
        "LANG": "C.UTF-8",
    }

"""Linux namespace sandbox for the external tools (Blender, ffmpeg, ffprobe).

``PR_SET_DUMPABLE=0`` (:func:`app.security.subproc.protect_parent`) protects the
API's ``/proc/<pid>/environ`` and memory, but **not** ``/proc/<pid>/cmdline``:
any same-uid process can read the API's argv (CX-15). The real fix is to stop
the child from seeing the API process at all, so each tool runs in fresh
unprivileged namespaces with its own ``/proc``:

* **bwrap** (bubblewrap, preferred): user, PID, mount, network, IPC, UTS and
  cgroup namespaces (``--unshare-all``); new ``/proc`` and minimal ``/dev``;
  read-only root; private ``/tmp``; the per-run work directory is the only
  writable bind; home, repository (``.env``) and ``DATA_DIR`` are covered by
  empty tmpfs; all capabilities dropped; ``--die-with-parent``, ``--new-session``.
* **unshare** (util-linux fallback): user, PID, mount, network, IPC and UTS
  namespaces with a fresh ``/proc`` (``--mount-proc``); sensitive directories
  are covered by read-only, mode-000 tmpfs; the tool is then exec'd through
  ``setpriv`` with no capabilities and ``no_new_privs`` so it cannot unmount
  them. It does **not** make the root read-only and ``/tmp`` is shared: install
  bubblewrap for filesystem isolation.

Policy (``LINUX_SANDBOX``):

* ``required`` — refuse to run a tool when no backend works.
* ``auto`` (default) — use a backend when one works; when none does, refuse in
  production and run unwrapped with a loud error log in development.
* ``off`` — never wrap (e.g. the tools already run in a dedicated sandbox via a
  wrapper ``BLENDER_BIN``/``FFMPEG_BIN``); logged once as a warning.

Whether a backend actually works is probed once per process by running
``/bin/true`` through it (unprivileged user namespaces may be disabled by
sysctl, AppArmor — Ubuntu 24.04 — or a container's seccomp profile).
"""

from __future__ import annotations

import functools
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_run = subprocess.run  # bound at import: tests that monkeypatch subprocess.run never see the probe

# util-linux / bubblewrap locations only (never the caller's PATH)
TOOL_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin"

log = logging.getLogger(__name__)

MODES = ("required", "auto", "off")
BACKENDS = ("bwrap", "unshare")

# Mounts sensitive directories over with an empty, read-only, mode-000 tmpfs and
# then drops every capability before exec, so the tool cannot undo the mounts.
_UNSHARE_SCRIPT = (
    'set -e; n="$1"; shift; '
    'while [ "$n" -gt 0 ]; do mount -t tmpfs -o ro,mode=000,size=4k hb-hidden "$1"; shift; n=$((n-1)); done; '
    'exec setpriv --no-new-privs --inh-caps=-all --bounding-set=-all -- "$@"'
)

_state = {
    "mode": os.environ.get("LINUX_SANDBOX", "auto"),
    "production": os.environ.get("APP_ENV") == "production",
}
_warned: set[str] = set()


class SandboxUnavailable(RuntimeError):
    """No working Linux sandbox backend and the policy forbids running unwrapped."""


def configure(mode: str, production: bool) -> None:
    if mode not in MODES:
        raise ValueError(f"LINUX_SANDBOX must be one of {MODES}")
    _state["mode"] = mode
    _state["production"] = production


def is_linux() -> bool:
    return sys.platform == "linux"


def _warn_once(key: str, level: int, msg: str, *args) -> None:
    if key not in _warned:
        _warned.add(key)
        log.log(level, msg, *args)


def _real(p: Path | str) -> str:
    return os.path.realpath(str(p))


def _inside(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def sensitive_paths(deny_read: list[Path] | None = None) -> list[str]:
    """Directories the tool must never read (same set as the macOS Seatbelt profile)."""
    from ..config import BACKEND_DIR, REPO_DIR

    paths = [Path.home(), REPO_DIR, BACKEND_DIR / ".env", Path.home() / ".ssh", *(deny_read or [])]
    out: list[str] = []
    for p in paths:
        r = _real(p)
        if os.path.isdir(r) and r != "/" and r not in out:
            out.append(r)
    return out


def keep_paths(exe: str | Path) -> list[str]:
    """Read-only paths the tool needs even inside a hidden directory: its install dir and Python."""
    out = []
    for p in (Path(_real(exe)).parent, Path(sys.prefix), Path(sys.base_prefix)):
        r = _real(p)
        if r != "/" and r not in out:
            out.append(r)
    return out


def bwrap_command(bwrap: str, cmd: list[str], work: Path, hide: list[str], keep: list[str]) -> list[str]:
    """bwrap argv: read-only root, then the path mounts ordered parents-first.

    bwrap applies mounts in argv order and a later mount over an ancestor hides
    everything an earlier one did below it. So every hide (tmpfs), keep
    (read-only re-bind) and the work dir (writable bind) is emitted in order of
    path length, so the deepest path wins: a sensitive dir nested in a re-exposed
    tool dir is covered again, and the work dir always ends up writable even when
    it lives under ``/tmp`` or a hidden dir. A mount is skipped when it changes
    nothing (hide under a tmpfs, keep already visible via the read-only root).
    """
    w = _real(work)
    # tie on the same path: hide < keep < work (the tool must be able to run / write)
    ops = sorted(
        [("tmpfs", "/tmp"), *(("tmpfs", h) for h in hide), *(("keep", k) for k in keep), ("work", w)],
        key=lambda op: (len(op[1]), ("tmpfs", "keep", "work").index(op[0])),
    )
    emitted: list[tuple[str, str]] = []

    def hidden(p: str) -> bool:  # state at p = the last emitted mount covering it
        for kind, q in reversed(emitted):
            if _inside(p, q):
                return kind == "tmpfs"
        return False

    mounts: list[str] = []
    for kind, p in ops:
        if kind == "tmpfs" and (p == "/tmp" or not hidden(p)):
            mounts += ["--tmpfs", p]
        elif kind == "keep" and hidden(p):
            mounts += ["--ro-bind", p, p]
        elif kind == "work":
            mounts += ["--bind", p, p]
        else:
            continue
        emitted.append((kind, p))
    args = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        *mounts,  # starts with a fresh /tmp: other jobs' temp files are gone
        "--chdir",
        w,
        "--",
        *cmd,
    ]
    return args


def unshare_command(unshare: str, cmd: list[str], work: Path, hide: list[str], keep: list[str]) -> list[str]:
    w = _real(work)
    # A tmpfs over a directory would also hide the work dir / binaries inside it.
    hidden: list[str] = []
    for h in sorted(set(hide), key=len):  # parents first; nested paths are already covered
        if any(_inside(h, p) for p in hidden):
            continue
        if any(_inside(k, h) for k in (w, *keep)):
            _warn_once(f"unshare-skip:{h}", logging.WARNING, "linux sandbox (unshare): cannot hide %s", h)
            continue
        hidden.append(h)
    return [
        unshare,
        "--user",
        "--map-root-user",
        "--pid",
        "--fork",
        "--kill-child",
        "--mount-proc",
        "--net",
        "--ipc",
        "--uts",
        "--",
        "/bin/sh",
        "-c",
        _UNSHARE_SCRIPT,
        "hb-sandbox",
        str(len(hidden)),
        *hidden,
        *cmd,
    ]


def build(backend: str, path: str, cmd: list[str], work: Path, hide: list[str], keep: list[str]) -> list[str]:
    if backend == "bwrap":
        return bwrap_command(path, cmd, work, hide, keep)
    if backend == "unshare":
        return unshare_command(path, cmd, work, hide, keep)
    raise ValueError(backend)


def _locate(backend: str) -> str | None:
    if backend == "unshare":
        found = shutil.which("unshare", path=TOOL_PATH)
        ok = found and shutil.which("setpriv", path=TOOL_PATH) and shutil.which("mount", path=TOOL_PATH)
        return found if ok else None
    return shutil.which(backend, path=TOOL_PATH)


@functools.cache
def probe(backend: str) -> str | None:
    """Path of the backend binary if it can actually create the namespaces here, else None."""
    if not is_linux():
        return None
    path = _locate(backend)
    if path is None:
        return None
    with tempfile.TemporaryDirectory(prefix="hb-sbx-probe-") as tmp:
        cmd = build(backend, path, ["/bin/true"], Path(tmp), [], [])
        try:
            r = _run(
                cmd,
                cwd=tmp,
                env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": tmp, "TMPDIR": tmp},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("linux sandbox: %s probe failed: %s", backend, type(e).__name__)
            return None
    if r.returncode != 0:
        log.warning(
            "linux sandbox: %s unusable (%s)", backend, r.stderr[-300:].decode(errors="replace").strip()
        )
        return None
    return path


def available_backend() -> tuple[str, str] | None:
    for backend in BACKENDS:
        path = probe(backend)
        if path:
            return backend, path
    return None


def contain(
    cmd: list[str],
    work: Path,
    *,
    exe: str | Path,
    deny_read: list[Path] | None = None,
    label: str = "tool",
) -> list[str]:
    """Wrap ``cmd`` in the Linux sandbox according to ``LINUX_SANDBOX``. No-op off Linux.

    Raises :class:`SandboxUnavailable` when the policy requires a sandbox and none works.
    """
    if not is_linux():
        return cmd
    mode = _state["mode"]
    if mode == "off":
        _warn_once("off", logging.WARNING, "LINUX_SANDBOX=off: %s runs without namespace isolation", label)
        return cmd
    found = available_backend()
    if found is None:
        if mode == "required" or _state["production"]:
            log.error("linux sandbox unavailable: refusing to run %s (LINUX_SANDBOX=%s)", label, mode)
            raise SandboxUnavailable(label)
        _warn_once(
            "unsandboxed",
            logging.ERROR,
            "SECURITY: no Linux sandbox (bwrap/unshare) works on this host; %s runs UNSANDBOXED and can read "
            "the API process's /proc/<pid>/cmdline and the API user's files. Development only — production "
            "refuses. Install bubblewrap and enable unprivileged user namespaces (docs/DEPLOY.md §5).",
            label,
        )
        return cmd
    backend, path = found
    return build(backend, path, cmd, work, sensitive_paths(deny_read), keep_paths(exe))


def status() -> str:
    """One-line description for the startup log."""
    if not is_linux():
        return "not linux"
    if _state["mode"] == "off":
        return "off"
    found = available_backend()
    return f"{found[0]} ({_state['mode']})" if found else f"UNAVAILABLE ({_state['mode']})"

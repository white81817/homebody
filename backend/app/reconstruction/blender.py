"""Run a model-generated Blender script in a constrained subprocess.

Only when ``BLENDER_BIN`` is configured — and, with ``APP_ENV=production``, only
when ``BLENDER_SANDBOX`` declares the external isolation (container/microVM);
otherwise scripts are stored, not run. Uploaded ``.blend`` files are never
accepted: the only .blend files are the ones this runner writes.

Model-generated code is untrusted. Layers (defence in depth, NOT a security
boundary on its own — production should additionally run Blender in a
container/VM without network or secrets, see docs/SECURITY.md and docs/DEPLOY.md):

1. Static screen: reject scripts that import process/network/file modules or
   use exec/eval/open/__import__ (the prompt forbids them; a hit means the
   script is not following the contract).
2. Fresh temporary working directory; environment reduced to PATH/HOME/TMPDIR
   (no API keys or other secrets are inherited).
3. ``--background --factory-startup --disable-autoexec``; the user script is
   executed by a host-side driver that then saves .blend and exports GLB.
4. Hard wall-clock timeout (process group killed), RLIMIT_CPU and
   RLIMIT_FSIZE; output files size-capped.
5. macOS (``BLENDER_DENY_NETWORK``, default on): ``sandbox-exec`` profile per run
   (:func:`sandbox_profile`) — no network, writes only to the work directory,
   no reads of the home directory, repository/``.env``, data directory or
   other temp files. Seatbelt is deprecated by Apple and not a hardened
   boundary either. Linux: fresh user/PID/mount/network namespaces with their
   own /proc via bubblewrap or util-linux ``unshare``
   (:mod:`app.security.linux_sandbox`, policy ``LINUX_SANDBOX``) — still not
   a VM boundary, hence ``BLENDER_SANDBOX`` in production.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..config import BACKEND_DIR, REPO_DIR
from ..security import linux_sandbox
from ..security.subproc import read_output, scrubbed_env, with_limits

log = logging.getLogger(__name__)

_FORBIDDEN = re.compile(
    r"(^|\W)(import\s+(os|sys|subprocess|socket|urllib|http|requests|shutil|ctypes|multiprocessing|pathlib|importlib)\b"
    r"|from\s+(os|sys|subprocess|socket|urllib|http|requests|shutil|ctypes|multiprocessing|pathlib|importlib)\b"
    r"|__import__|\bexec\s*\(|\beval\s*\(|\bopen\s*\(|\bcompile\s*\(|bpy\.ops\.wm\.(open|save|quit)"
    r"|bpy\.ops\.export_|bpy\.ops\.import_|bpy\.app\.handlers|\bgetattr\s*\()",
    re.MULTILINE,
)

DRIVER = r"""
import sys
import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
script_path, glb_path, blend_path = argv[:3]
with open(script_path, encoding="utf-8") as f:
    source = f.read()
exec(compile(source, "model_script.py", "exec"), {"__name__": "__main__", "bpy": bpy})
bpy.ops.wm.save_as_mainfile(filepath=blend_path, compress=True)
bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB")
"""


def _q(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _sbpl_paths(paths, kind: str = "subpath") -> str:
    return " ".join(f"({kind} {_q(os.path.realpath(str(p)))})" for p in paths)


def _ancestors(paths) -> list[str]:
    out: set[str] = set()
    for p in paths:
        out.update(str(a) for a in Path(os.path.realpath(str(p))).parents)
    return sorted(out)


def sandbox_profile(work: Path, blender_bin: Path, deny_read: list[Path] | None = None) -> str:
    """macOS Seatbelt profile for one run (rules are last-match-wins).

    No network; no file writes outside the per-run work directory; no reads of
    the user's home, the repository (``backend/.env``), the data directory,
    other temporary files (other jobs' uploads) or mounted volumes — except the
    work directory, the Blender installation and the Python runtime (plus
    ``stat`` of their parent directories, which path resolution needs).
    """
    home = Path.home()
    broad = [
        home,
        REPO_DIR,
        Path(tempfile.gettempdir()),
        Path("/private/tmp"),
        Path("/private/var/tmp"),
        Path("/Volumes"),
    ]
    blender_root = Path(os.path.realpath(str(blender_bin))).parent
    allowed = [work, blender_root, Path(sys.prefix), Path(sys.base_prefix)]
    sensitive = [*(deny_read or []), BACKEND_DIR / ".env", home / ".ssh"]
    parents = " ".join(f"(literal {_q(a)})" for a in _ancestors(allowed))
    return (
        "(version 1)(allow default)(deny network*)"
        "(deny process-info*)(allow process-info* (target self))"
        '(deny sysctl-read (sysctl-name-prefix "kern.procargs"))'
        "(deny signal)(allow signal (target self))"
        f"(deny file-read* {_sbpl_paths(broad)})"
        f"(allow file-read-metadata {parents})"
        f"(allow file-read* {_sbpl_paths(allowed)})"
        f"(deny file-read* {_sbpl_paths(sensitive)})"
        f'(deny file-write* (subpath "/"))'
        f'(allow file-read* file-write* {_sbpl_paths([work])} (subpath "/dev"))'
    )


class ScriptRejected(Exception):
    pass


@dataclass
class BlenderResult:
    ok: bool
    glb: bytes | None = None
    blend: bytes | None = None
    error: str | None = None
    """Short, safe reason (never the script's stderr)."""


def screen_script(source: str) -> None:
    m = _FORBIDDEN.search(source)
    if m:
        raise ScriptRejected(f"forbidden construct: {m.group(0).strip()[:40]}")


def run_blender(
    blender_bin: Path,
    source: str,
    *,
    timeout_s: float,
    max_output_bytes: int,
    deny_network: bool = True,
    deny_read: list[Path] | None = None,
) -> BlenderResult:
    try:
        screen_script(source)
    except ScriptRejected:
        log.warning("blender script rejected")
        return BlenderResult(ok=False, error="script_rejected")
    with tempfile.TemporaryDirectory(prefix="hb-blender-") as tmp:
        work = Path(os.path.realpath(tmp))
        (work / "model_script.py").write_text(source, encoding="utf-8")
        (work / "driver.py").write_text(DRIVER, encoding="utf-8")
        glb, blend = work / "out.glb", work / "out.blend"
        cmd = [
            str(blender_bin),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(work / "driver.py"),
            "--",
            str(work / "model_script.py"),
            str(glb),
            str(blend),
        ]
        cmd = with_limits(cmd, int(timeout_s) + 5, max_output_bytes, "blender")
        if deny_network and sys.platform == "darwin":
            if not Path("/usr/bin/sandbox-exec").is_file():
                return BlenderResult(ok=False, error="sandbox_unavailable")
            profile = sandbox_profile(work, blender_bin, deny_read)
            cmd = ["/usr/bin/sandbox-exec", "-p", profile, *cmd]
        elif linux_sandbox.is_linux():
            try:
                cmd = linux_sandbox.contain(cmd, work, exe=blender_bin, deny_read=deny_read, label="blender")
            except linux_sandbox.SandboxUnavailable:
                return BlenderResult(ok=False, error="sandbox_unavailable")
        env = scrubbed_env(tmp)
        proc = subprocess.Popen(
            cmd,
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return BlenderResult(ok=False, error="timeout")
        if proc.returncode != 0:
            log.info("blender exited %s", proc.returncode)
            return BlenderResult(ok=False, error=f"exit_{proc.returncode}")
        glb_bytes = read_output(glb, max_output_bytes)
        if glb_bytes is None:
            return BlenderResult(ok=False, error="no_output")
        if not glb_bytes.startswith(b"glTF"):
            return BlenderResult(ok=False, error="invalid_glb")
        blend_bytes = read_output(blend, max_output_bytes)
        return BlenderResult(ok=True, glb=glb_bytes, blend=blend_bytes)


def blender_available(blender_bin: Path | None) -> bool:
    return bool(blender_bin) and (
        Path(str(blender_bin)).is_file() or shutil.which(str(blender_bin)) is not None
    )

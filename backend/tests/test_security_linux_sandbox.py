"""Linux namespace sandbox for Blender/ffmpeg/ffprobe (app/security/linux_sandbox.py, CX-15).

Policy and command-shape tests run everywhere. The behavioural tests need Linux
with unprivileged user namespaces; elsewhere they skip. CI sets
``HB_REQUIRE_LINUX_SANDBOX=bwrap,unshare`` so a missing backend fails instead of
skipping there."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from app.errors import ApiError
from app.security import linux_sandbox
from app.security.subproc import scrubbed_env

REQUIRED = {b for b in os.environ.get("HB_REQUIRE_LINUX_SANDBOX", "").split(",") if b}
FAKE = ("bwrap", "/usr/bin/bwrap")


@pytest.fixture
def linux(monkeypatch):
    """Pretend to be Linux with a chosen backend availability."""

    def setup(found, mode="auto", production=False):
        monkeypatch.setattr(linux_sandbox, "is_linux", lambda: True)
        monkeypatch.setattr(linux_sandbox, "available_backend", lambda: found)
        linux_sandbox.configure(mode, production)
        linux_sandbox._warned.clear()

    return setup


# --- policy -------------------------------------------------------------------


def test_noop_off_linux(monkeypatch):
    monkeypatch.setattr(linux_sandbox, "is_linux", lambda: False)
    assert linux_sandbox.contain(["/x"], Path("/tmp"), exe="/x") == ["/x"]


@pytest.mark.parametrize(("mode", "production"), [("required", False), ("required", True), ("auto", True)])
def test_refuses_without_backend(linux, mode, production, tmp_path):
    linux(None, mode, production)
    with pytest.raises(linux_sandbox.SandboxUnavailable):
        linux_sandbox.contain(["/x"], tmp_path, exe="/x")


def test_auto_dev_runs_unwrapped_with_loud_error(linux, tmp_path, caplog):
    linux(None, "auto", False)
    with caplog.at_level(logging.ERROR, logger=linux_sandbox.__name__):
        assert linux_sandbox.contain(["/x"], tmp_path, exe="/x") == ["/x"]
    assert any("UNSANDBOXED" in r.getMessage() for r in caplog.records)


def test_off_never_wraps(linux, tmp_path, caplog):
    linux(FAKE, "off", True)
    with caplog.at_level(logging.WARNING, logger=linux_sandbox.__name__):
        assert linux_sandbox.contain(["/x"], tmp_path, exe="/x") == ["/x"]
    assert any("LINUX_SANDBOX=off" in r.getMessage() for r in caplog.records)


def test_available_backend_wraps_even_when_off_is_not_set(linux, tmp_path):
    linux(FAKE, "auto", True)
    cmd = linux_sandbox.contain(["/opt/ff/ffmpeg", "-i", "x"], tmp_path, exe="/opt/ff/ffmpeg")
    assert cmd[0] == "/usr/bin/bwrap" and cmd[-3:] == ["/opt/ff/ffmpeg", "-i", "x"]


def test_invalid_mode_rejected():
    with pytest.raises(ValueError):
        linux_sandbox.configure("maybe", False)


def test_media_maps_refusal_to_503(linux, tmp_path):
    from app.reconstruction.media import _contained

    linux(None, "required")
    with pytest.raises(ApiError) as err:
        _contained(["/usr/bin/ffprobe"], tmp_path)
    assert err.value.status == 503 and err.value.code == "VIDEO_SANDBOX_UNAVAILABLE"


def test_blender_refuses_without_sandbox(linux, tmp_path, monkeypatch):
    from app.reconstruction import blender

    linux(None, "required")
    monkeypatch.setattr(blender.subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    res = blender.run_blender(
        Path(sys.executable), "import bpy\n", timeout_s=5, max_output_bytes=10**6, deny_network=False
    )
    assert res.error == "sandbox_unavailable"


def test_blender_is_wrapped_on_linux(linux, tmp_path, monkeypatch):
    from app.reconstruction import blender

    linux(FAKE, "auto")
    seen = {}

    class Stop(Exception):
        pass

    def popen(cmd, **kw):
        seen["cmd"] = cmd
        raise Stop

    monkeypatch.setattr(blender.subprocess, "Popen", popen)
    with pytest.raises(Stop):
        blender.run_blender(
            Path(sys.executable), "import bpy\n", timeout_s=5, max_output_bytes=10**6, deny_network=False
        )
    cmd = seen["cmd"]
    assert cmd[0] == "/usr/bin/bwrap" and "--unshare-all" in cmd
    assert cmd[cmd.index("--") + 1] == "/bin/sh"  # rlimits apply inside the namespaces


def test_production_start_refused_when_required_and_unavailable(monkeypatch, tmp_path):
    from apiutil import make_settings

    monkeypatch.setattr(linux_sandbox, "is_linux", lambda: True)
    monkeypatch.setattr(linux_sandbox, "available_backend", lambda: None)
    s = make_settings(tmp_path, linux_sandbox="required")
    assert any("LINUX_SANDBOX=required" in p for p in s.production_problems())
    assert not any("LINUX_SANDBOX" in p for p in make_settings(tmp_path).production_problems())


# --- command shape --------------------------------------------------------------


def _pairs(cmd: list[str], flag: str) -> list[str]:
    return [cmd[i + 1] for i, a in enumerate(cmd) if a == flag]


def _inside(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def _view(head: list[str], path: str) -> str:
    """What ``path`` looks like inside the sandbox: replay bwrap's mounts in argv order;
    the last mount on ``path`` or an ancestor decides ("hidden" / "ro" / "rw")."""
    arity = {"--ro-bind": 2, "--bind": 2, "--tmpfs": 1, "--dev": 1, "--proc": 1}
    arity |= {"--cap-drop": 1, "--chdir": 1}
    state, i = "host", 1  # head[0] is the bwrap binary
    while i < len(head):
        flag = head[i]
        if flag in ("--ro-bind", "--bind") and _inside(path, head[i + 2]):
            state = "ro" if flag == "--ro-bind" else "rw"
        elif flag == "--tmpfs" and _inside(path, head[i + 1]):
            state = "hidden"
        i += 1 + arity.get(flag, 0)
    return state


@pytest.mark.parametrize("base", ["pytest", "/tmp/hb-shape", "/srv/hb-shape"])
def test_bwrap_command_shape(tmp_path, base):
    """Holds wherever tmp_path lives (CI: under /tmp, which bwrap already covers)."""
    root = tmp_path if base == "pytest" else Path(base)
    home = root / "home"
    keep = home / "blender"
    nested = keep / "secrets"  # sensitive dir inside the re-exposed tool dir
    data = "/tmp/hb-data"  # DATA_DIR under /tmp
    work = Path("/tmp/hb-blender-x")
    hide = [str(home), data, str(nested)]
    cmd = linux_sandbox.bwrap_command("bwrap", ["/bin/sh", "-c", "x"], work, hide, [str(keep), "/usr"])
    head = cmd[: cmd.index("--")]
    for flag in ("--unshare-all", "--die-with-parent", "--new-session"):
        assert flag in head
    assert _pairs(head, "--cap-drop") == ["ALL"]
    assert head[head.index("--ro-bind") : head.index("--ro-bind") + 3] == ["--ro-bind", "/", "/"]
    assert _pairs(head, "--proc") == ["/proc"] and _pairs(head, "--dev") == ["/dev"]
    assert _pairs(head, "--tmpfs")[0] == "/tmp"  # fresh /tmp before any re-bind
    # Every sensitive dir (and anything below it) ends up under a tmpfs and is never re-exposed.
    for h in hide:
        assert _view(head, h) == "hidden", (h, head)
        assert _view(head, h + "/.env") == "hidden", (h, head)
    assert _view(head, "/tmp/other-job") == "hidden"
    # A tmpfs is only added where it changes something (no redundant mount under /tmp / home).
    assert data not in _pairs(head, "--tmpfs")
    # The tool's install dir inside a hidden dir is re-exposed read-only; /usr is already visible.
    assert _view(head, str(keep / "blender")) == "ro"
    assert str(keep) in _pairs(head, "--ro-bind") and "/usr" not in _pairs(head, "--ro-bind")
    assert _view(head, "/usr/lib") == "ro" and _view(head, "/etc/passwd") == "ro"
    # The work dir is the only writable mount, bound after every tmpfs over it.
    real = os.path.realpath(work)
    assert _pairs(head, "--bind") == [real] and _view(head, real + "/out.glb") == "rw"
    covering = [i for i, a in enumerate(head) if a == "--tmpfs" and _inside(real, head[i + 1])]
    assert head.index("--bind") > max(covering, default=-1)  # (macOS: /tmp → /private/tmp)
    assert head[-2:] == ["--chdir", real]
    assert cmd[cmd.index("--") + 1 :] == ["/bin/sh", "-c", "x"]


def test_bwrap_work_dir_inside_hidden_dir_stays_writable_and_alone(tmp_path):
    data = tmp_path / "data"
    work = data / "jobs" / "x"
    cmd = linux_sandbox.bwrap_command("bwrap", ["/x"], work, [str(data)], [])
    head = cmd[: cmd.index("--")]
    real = os.path.realpath(work)
    assert _view(head, real) == "rw"
    assert _view(head, str(data / "homebody.sqlite3")) == "hidden"
    assert _view(head, str(data / "jobs" / "y")) == "hidden"


def test_bwrap_keep_cannot_reexpose_hidden_child():
    """Tool installed at the root of home: home is re-bound read-only, but the repo
    and ~/.ssh inside it are covered again."""
    home = "/home/app"
    cmd = linux_sandbox.bwrap_command(
        "bwrap", ["/x"], Path("/tmp/w"), [home, f"{home}/repo", f"{home}/.ssh"], [home]
    )
    head = cmd[: cmd.index("--")]
    assert _view(head, f"{home}/blender") == "ro"
    assert _view(head, f"{home}/repo/backend/.env") == "hidden"
    assert _view(head, f"{home}/.ssh/id_ed25519") == "hidden"


def test_unshare_command_shape(tmp_path):
    work = tmp_path / "work"
    data = tmp_path / "data"
    cmd = linux_sandbox.unshare_command(
        "unshare", ["/usr/bin/ffmpeg", "-i", "x"], work, [str(data), str(tmp_path)], []
    )
    head = cmd[: cmd.index("--")]
    for flag in ("--user", "--map-root-user", "--pid", "--fork", "--kill-child", "--mount-proc", "--net"):
        assert flag in head
    rest = cmd[cmd.index("--") + 1 :]
    assert (
        rest[:2] == ["/bin/sh", "-c"]
        and "setpriv --no-new-privs" in rest[2]
        and "bounding-set=-all" in rest[2]
    )
    # tmp_path contains the work dir, so it cannot be covered; data can
    assert rest[4:] == ["1", str(data), "/usr/bin/ffmpeg", "-i", "x"]


def test_unshare_hides_nested_paths_once(tmp_path):
    """A mode-000 tmpfs over home would make mounting over home/repo fail (set -e)."""
    home, keep = tmp_path / "home", tmp_path / "home" / "blender"
    repo = home / "repo"
    cmd = linux_sandbox.unshare_command("unshare", ["/x"], Path("/tmp/w"), [str(repo), str(home)], [])
    assert cmd[cmd.index("--") + 5 :] == ["1", str(home), "/x"]
    # home cannot be covered (the tool lives there), but the repo inside it still is
    cmd = linux_sandbox.unshare_command(
        "unshare", ["/x"], Path("/tmp/w"), [str(repo), str(home)], [str(keep)]
    )
    assert cmd[cmd.index("--") + 5 :] == ["1", str(repo), "/x"]


def test_sensitive_paths_cover_repo_home_and_data(tmp_path):
    from app.config import REPO_DIR

    paths = linux_sandbox.sensitive_paths([tmp_path])
    assert os.path.realpath(REPO_DIR) in paths and os.path.realpath(Path.home()) in paths
    assert os.path.realpath(tmp_path) in paths


# --- behaviour on a real Linux host ---------------------------------------------------

PROBE = """#!{python}
import json, os, socket, sys
ppid, port, secret, outside, out = sys.argv[1:6]
res = {{}}
for name in ("cmdline", "environ"):
    try:
        with open("/proc/%s/%s" % (ppid, name), "rb") as f:
            res[name] = "leaked" if b"hb-synthetic-argv" in f.read() or name == "environ" else "no-marker"
    except OSError:
        res[name] = "denied"
try:
    open(secret, "rb").read()
    res["secret"] = "leaked"
except OSError:
    res["secret"] = "denied"
try:
    socket.create_connection(("127.0.0.1", int(port)), timeout=2).close()
    res["network"] = "allowed"
except OSError:
    res["network"] = "denied"
try:
    open(outside, "w").write("x")
    res["write_outside"] = "allowed"
except OSError:
    res["write_outside"] = "denied"
with open(out, "w") as f:
    json.dump(res, f)
"""


@pytest.mark.skipif(sys.platform != "linux", reason="Linux namespaces only")
@pytest.mark.parametrize("backend", linux_sandbox.BACKENDS)
def test_backend_hides_parent_network_and_data(backend, tmp_path):
    path = linux_sandbox.probe(backend)
    if path is None:
        assert backend not in REQUIRED, f"{backend} must work on this host (HB_REQUIRE_LINUX_SANDBOX)"
        pytest.skip(f"{backend} cannot create unprivileged namespaces here")
    work, data, outside = tmp_path / "work", tmp_path / "data", tmp_path / "outside"
    for d in (work, data, outside):
        d.mkdir()
    (data / "homebody.sqlite3").write_text("secret plans")
    probe = work / "probe"
    probe.write_text(PROBE.format(python=sys.executable))
    probe.chmod(0o755)
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    parent = """
import os, subprocess, sys, json
from pathlib import Path
from app.security import linux_sandbox
from app.security.subproc import scrubbed_env
backend, path, probe, port, data, outside = sys.argv[1:7]
work = Path(probe).parent
for name, wrap in (("sandboxed", True), ("control", False)):
    secret = data + "/homebody.sqlite3"
    cmd = [probe, str(os.getpid()), port, secret, outside + "/" + name, str(work / (name + ".json"))]
    if wrap:
        cmd = linux_sandbox.build(backend, path, cmd, work, [data], linux_sandbox.keep_paths(sys.executable))
    subprocess.run(cmd, env=scrubbed_env(str(work)), cwd=work, check=True, timeout=30)
"""
    try:
        subprocess.run(
            [
                sys.executable,
                "-c",
                parent,
                backend,
                path,
                str(probe),
                str(port),
                str(data),
                str(outside),
                "hb-synthetic-argv",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env={"PATH": "/usr/bin:/bin"},
            check=True,
            timeout=60,
        )
    finally:
        listener.close()
    sandboxed = json.loads((work / "sandboxed.json").read_text())
    control = json.loads((work / "control.json").read_text())
    # Control proves the probe can see each channel without the sandbox.
    assert control["cmdline"] == "leaked" and control["secret"] == "leaked", control
    assert control["network"] == "allowed" and control["write_outside"] == "allowed", control
    assert sandboxed["cmdline"] == sandboxed["environ"] == "denied", sandboxed  # parent not in this PID ns
    assert sandboxed["secret"] == "denied" and sandboxed["network"] == "denied", sandboxed
    if backend == "bwrap":  # read-only root; unshare leaves the API user's files writable (documented)
        assert sandboxed["write_outside"] == "denied", sandboxed


@pytest.mark.skipif(sys.platform != "linux", reason="Linux namespaces only")
def test_real_tool_invocation_through_contain(tmp_path):
    """End to end: media._contained → working tool, output written to the work dir."""
    from app.reconstruction.media import _contained

    if linux_sandbox.available_backend() is None:
        assert not REQUIRED
        pytest.skip("no Linux sandbox backend here")
    linux_sandbox.configure("required", production=True)
    cmd = _contained(["/bin/sh", "-c", "echo ok > out.txt"], tmp_path)
    subprocess.run(cmd, env=scrubbed_env(str(tmp_path)), cwd=tmp_path, check=True, timeout=30)
    assert (tmp_path / "out.txt").read_text() == "ok\n"

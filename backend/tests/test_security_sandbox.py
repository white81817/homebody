"""Containment of model-generated Blender code (app/reconstruction/blender.py).

The static screen is a contract check, not a boundary (it is bypassable); the
boundary is the subprocess: scrubbed env, temp dir, timeout, rlimits and — on
macOS — a per-run Seatbelt profile. Production refuses to run Blender unless
BLENDER_SANDBOX declares external isolation (test_security_platform.py)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from app.config import REPO_DIR
from app.reconstruction.blender import run_blender, sandbox_profile, screen_script

DARWIN_SANDBOX = sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists()
BLENDER = shutil.which("blender")

BYPASS = (
    "import bpy\n"
    "b = __builtins__ if isinstance(__builtins__, dict) else __builtins__.__dict__\n"
    "o = b['op' + 'en']\n"
)


def test_static_screen_is_a_contract_check_only():
    screen_script(BYPASS)  # passes the screen: the subprocess sandbox must contain it


def probe(tmp_path: Path, targets: dict[str, str]) -> Path:
    """A fake 'blender' that tries reads/writes and reports the outcome inside a GLB."""
    path = tmp_path / "probe-blender"
    path.write_text(
        f"""#!{sys.executable}
import json, os, sys
args = sys.argv[sys.argv.index("--") + 1:]
glb = args[1]
result = {{}}
for name, target in {targets!r}.items():
    try:
        if name.startswith("write"):
            open(target, "w").write("x")
        else:
            open(target, "rb").read(1)
        result[name] = "allowed"
    except OSError:
        result[name] = "denied"
try:
    open(os.path.join(os.path.dirname(glb), "scratch.bin"), "w").write("ok")
    result["write_work"] = "allowed"
except OSError:
    result["write_work"] = "denied"
open(glb, "wb").write(b"glTF" + json.dumps(result).encode())
"""
    )
    path.chmod(0o755)
    return path


@pytest.mark.skipif(not DARWIN_SANDBOX, reason="macOS sandbox-exec only")
def test_seatbelt_denies_secrets_and_writes_outside_work(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "homebody.sqlite3").write_text("secret plans")
    targets = {
        "read_data_dir": str(data / "homebody.sqlite3"),
        "read_repo": str(REPO_DIR / "README.md"),
        "read_home": str(Path.home() / ".zshrc"),
        "write_outside": str(tmp_path / "escaped.txt"),
    }
    res = run_blender(probe(tmp_path, targets), "import bpy\n", timeout_s=30, max_output_bytes=10**6,
                      deny_read=[data])  # fmt: skip
    assert res.ok, res.error
    seen = json.loads(res.glb[4:])
    assert seen == {
        "read_data_dir": "denied",
        "read_repo": "denied",
        "read_home": "denied",
        "write_outside": "denied",
        "write_work": "allowed",
    }
    assert not (tmp_path / "escaped.txt").exists()


def test_profile_shape(tmp_path):
    p = sandbox_profile(tmp_path / "w", tmp_path / "blender", [tmp_path / "data"])
    assert p.startswith("(version 1)(allow default)(deny network*)")
    assert '(deny file-write* (subpath "/"))' in p
    assert p.index("(deny file-read*") < p.index("(allow file-read*")
    # sensitive paths are denied after the allow-list, so they win (last match)
    assert p.rindex(str((tmp_path / "data").resolve())) > p.index("(allow file-read*")
    weird = sandbox_profile(Path('/tmp/a"b)(allow network*)'), tmp_path / "blender")
    assert '(allow network*)"' in weird and '\\"' in weird  # quoted, not injected


@pytest.mark.skipif(not (DARWIN_SANDBOX and BLENDER), reason="needs real Blender on macOS")
def test_real_blender_cannot_read_the_repository():
    script = (
        BYPASS
        + "import bpy\n"
        + "try:\n"
        + f"    o({str(REPO_DIR / 'README.md')!r}).read(); name = 'LEAKED'\n"
        + "except Exception:\n"
        + "    name = 'CONTAINED'\n"
        + "bpy.ops.mesh.primitive_cube_add(size=1)\n"
        + "bpy.context.active_object.name = name\n"
    )
    res = run_blender(Path(BLENDER), script, timeout_s=120, max_output_bytes=50_000_000)
    assert res.ok, res.error
    assert b"CONTAINED" in res.glb and b"LEAKED" not in res.glb


def test_timeout_kills_the_process_group(tmp_path):
    path = tmp_path / "sleepy-blender"
    path.write_text(
        f"#!{sys.executable}\nimport subprocess, time\nsubprocess.Popen(['sleep', '60'])\ntime.sleep(60)\n"
    )
    path.chmod(0o755)
    res = run_blender(path, "import bpy\n", timeout_s=1, max_output_bytes=10**6, deny_network=False)
    assert res.error == "timeout"


@pytest.mark.skipif(not DARWIN_SANDBOX, reason="macOS sandbox-exec only")
def test_ffmpeg_runs_inside_the_same_profile(tmp_path):
    from app.reconstruction.media import _contained

    cmd = _contained(["/opt/homebrew/bin/ffmpeg", "-i", "x"], tmp_path)
    assert cmd[:2] == ["/usr/bin/sandbox-exec", "-p"] and "(deny network*)" in cmd[2]
    assert cmd[3:] == ["/opt/homebrew/bin/ffmpeg", "-i", "x"]


def test_scrubbed_env_and_unsafe_outputs(tmp_path, monkeypatch):
    from app.security.subproc import read_output, scrubbed_env

    monkeypatch.setenv("HB_TEST_MARKER", "parent-only")
    env = scrubbed_env(str(tmp_path))
    assert set(env) == {"PATH", "HOME", "TMPDIR", "LANG"}
    assert env["HOME"] == env["TMPDIR"] == str(tmp_path)
    marker = tmp_path / "marker"
    marker.write_bytes(b"sample")
    link = tmp_path / "out.blend"
    link.symlink_to(marker)
    assert read_output(link, 100) is None
    assert read_output(marker, 5) is None
    assert read_output(marker, 6) == b"sample"
    link.unlink()
    link.hardlink_to(marker)
    assert read_output(link, 100) is None


def test_media_launch_environment(tmp_path, monkeypatch):
    import subprocess

    from apiutil import png_bytes

    from app.reconstruction import media

    monkeypatch.setenv("HB_TEST_MARKER", "parent-only")
    calls = []

    def run(cmd, **kw):
        env = kw["env"]
        assert set(env) == {"PATH", "HOME", "TMPDIR", "LANG"}
        assert Path(env["HOME"]) == Path(env["TMPDIR"]) == Path(kw["cwd"])
        assert kw["stdin"] == kw["stderr"] == subprocess.DEVNULL
        calls.append(cmd)
        if "-show_entries" in cmd:
            return subprocess.CompletedProcess(cmd, 0, b'{"format":{"duration":"1"}}')
        assert kw["stdout"] == subprocess.DEVNULL
        (Path(kw["cwd"]) / "f001.png").write_bytes(png_bytes())
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(media.subprocess, "run", run)
    media.video_frames(
        b"\x00\x00\x00\x18ftypmp42" + bytes(32),
        ffmpeg_bin=sys.executable,
        ffprobe_bin=sys.executable,
        max_seconds=10,
        count=1,
        max_pixels=100000,
        max_edge=256,
    )
    assert len(calls) == 2


@pytest.mark.skipif(not (DARWIN_SANDBOX or sys.platform == "linux"), reason="OS-specific process privacy")
def test_child_cannot_inspect_synthetic_parent(tmp_path):
    """A contained child must not read its parent's environment, argv or process info.

    The parent starts with a synthetic environment marker and a synthetic argv
    marker (never real secrets). The probe tries every inspection channel and
    records a verdict per channel; a sandbox denial (EPERM, exec refused) is a
    pass, a leaked marker is a failure, and any unexpected probe crash fails the
    test (non-zero exit). The same probe is also run *without* the sandbox as a
    control: it must detect the leak there, otherwise the probe is blind and a
    "denied" result would prove nothing."""
    import os
    import subprocess

    if sys.platform == "linux" and os.geteuid() == 0:
        pytest.skip("requires an unprivileged worker without CAP_SYS_PTRACE")
    if sys.platform == "linux":
        from app.errors import ApiError
        from app.reconstruction.media import _contained
        from app.security import linux_sandbox

        if linux_sandbox.available_backend() is None:
            # Configured behaviour without namespaces: LINUX_SANDBOX=required refuses
            # (and auto refuses in production) instead of running the tool exposed.
            assert not os.environ.get("HB_REQUIRE_LINUX_SANDBOX"), "CI requires a working Linux sandbox"
            linux_sandbox.configure("required", production=False)
            with pytest.raises(ApiError) as err:
                _contained([sys.executable], tmp_path)
            assert err.value.code == "VIDEO_SANDBOX_UNAVAILABLE"
            pytest.skip("no unprivileged user namespaces on this host; refusal verified instead")
    child = tmp_path / "probe"
    child.write_text(f"""#!{sys.executable}
import ctypes, json, os, subprocess, sys
pid, out = int(sys.argv[-2]), sys.argv[-1]
MARKERS = (b"HB_TEST_MARKER=synthetic", b"hb-synthetic-argv")

def verdict(data):
    return "leaked" if any(m in data for m in MARKERS) else "no-marker"

res = {{"env_inherited": "HB_TEST_MARKER" in os.environ}}
if sys.platform == "linux":
    for name in ("environ", "cmdline"):
        try:
            with open("/proc/%d/%s" % (pid, name), "rb") as f:
                res[name] = verdict(f.read())
        except OSError:
            res[name] = "denied"
else:
    libc = ctypes.CDLL(None, use_errno=True)
    # sysctl(CTL_KERN=1, KERN_PROCARGS2=49, pid): the parent's argv + environment
    mib = (ctypes.c_int * 3)(1, 49, pid)
    size = ctypes.c_size_t(1 << 20)
    buf = ctypes.create_string_buffer(size.value)
    if libc.sysctl(mib, 3, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) == 0:
        res["procargs"] = verdict(buf.raw[: size.value])
    else:
        res["procargs"] = "denied"
    # proc_pidpath: the parent's executable path (process info)
    path = ctypes.create_string_buffer(4096)
    res["pidpath"] = "leaked" if libc.proc_pidpath(pid, path, 4096) > 0 else "denied"
    try:
        r = subprocess.run(["/bin/ps", "eww", "-p", str(pid)], capture_output=True)
        res["ps"] = verdict(r.stdout) if r.returncode == 0 else "denied"
    except OSError:  # exec of /bin/ps refused by the sandbox
        res["ps"] = "denied"
with open(out, "w") as f:
    json.dump(res, f)
""")
    child.chmod(0o755)
    parent = """
import os, subprocess, sys
from pathlib import Path
from app.security.subproc import scrubbed_env
from app.reconstruction.media import _contained
child = Path(sys.argv[1])
work = child.parent
argv = [str(child), str(os.getpid())]
env = scrubbed_env(str(work))
subprocess.run(_contained(argv + [str(work / "sandboxed.json")], work), env=env, cwd=work, check=True)
subprocess.run(argv + [str(work / "control.json")], env=env, cwd=work, check=True)
"""
    subprocess.run(
        [sys.executable, "-c", parent, str(child), "hb-synthetic-argv"],
        cwd=REPO_DIR / "backend",
        env={"HB_TEST_MARKER": "synthetic", "PATH": "/usr/bin:/bin", "LINUX_SANDBOX": "required"},
        check=True,
        timeout=30,
    )
    sandboxed = json.loads((tmp_path / "sandboxed.json").read_text())
    control = json.loads((tmp_path / "control.json").read_text())

    # Both runs get the scrubbed env, so the marker is never inherited directly.
    assert sandboxed["env_inherited"] is False and control["env_inherited"] is False
    channels = ("environ", "cmdline") if sys.platform == "linux" else ("procargs", "pidpath", "ps")
    # Control: without the sandbox the probe can see the parent — it is not blind.
    if sys.platform == "darwin":
        assert control["procargs"] == "leaked" and control["pidpath"] == "leaked", control
    else:  # same-uid argv is world-readable in /proc; only a PID namespace hides it (CX-15)
        assert control["cmdline"] == "leaked", control
    # Sandboxed: no channel leaks; a denial is the expected, passing outcome.
    assert all(sandboxed[c] != "leaked" for c in channels), sandboxed
    if sys.platform == "darwin":
        assert sandboxed["procargs"] == sandboxed["pidpath"] == "denied", sandboxed


def test_blender_launch_environment(tmp_path, monkeypatch):
    import subprocess

    from apiutil import make_settings

    monkeypatch.setenv("HB_TEST_MARKER", "parent-only")
    settings = make_settings(
        tmp_path, blender_sandbox="sandbox-exec", blender_bin=Path(sys.executable), blender_deny_network=False
    )
    assert not settings.blender_allowed

    class FakeProcess:
        returncode = 1

        def __init__(self, cmd, **kwargs):
            assert set(kwargs["env"]) == {"PATH", "HOME", "TMPDIR", "LANG"}
            assert kwargs["env"]["HOME"] == kwargs["env"]["TMPDIR"] == kwargs["cwd"]
            assert kwargs["stdin"] == kwargs["stdout"] == subprocess.DEVNULL

        def wait(self, timeout):
            pass

    monkeypatch.setattr(subprocess, "Popen", FakeProcess)
    result = run_blender(Path(sys.executable), "import bpy", timeout_s=5, max_output_bytes=1000)
    assert result.error == "exit_1"

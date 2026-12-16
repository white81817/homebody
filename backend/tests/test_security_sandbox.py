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

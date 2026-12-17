"""Upload intake for reconstruction: photos → frames, short video → keyframes.

Photos go through the same normalisation as floor plans (magic sniffing,
decoded-pixel cap, EXIF orientation, metadata stripped) and are re-encoded as
JPEG for the provider. Videos need ffmpeg/ffprobe (``FFMPEG_BIN``,
``FFPROBE_BIN``); without them only photos are accepted. Keyframes are sampled
evenly over the clip (deterministic), not by scene detection. Nothing is kept
on disk after the job is queued.

Video privacy and hardening: the container is chosen by magic bytes and forced
with ``-f`` (no format probing, so playlists/concat scripts are never parsed),
``-protocol_whitelist file`` blocks network protocols, only the
first video stream is decoded (``-map 0:v:0``; audio, subtitles, data streams,
chapters and container metadata such as GPS ``©xyz`` atoms are dropped with
``-an -sn -dn -map_metadata -1 -map_chapters -1``), the tools run with a
scrubbed environment and CPU/file-size limits (on macOS also inside the
Blender Seatbelt profile, on Linux inside fresh namespaces — see
:mod:`app.security.linux_sandbox`), and every extracted frame is
re-encoded through :func:`app.images.normalize_image` (pixels only).
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from ..errors import ApiError
from ..images import PreparedImage, normalize_image
from ..security import linux_sandbox
from ..security.sniff import sniff
from ..security.subproc import read_output, scrubbed_env, with_limits
from .base import Frame

VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm", "video/x-m4v"}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
DEMUXERS = {"mp4": "mov", "webm": "matroska"}
SANDBOX_EXEC = "/usr/bin/sandbox-exec"  # sniffed kind → forced ffmpeg demuxer


def ffmpeg_available(ffmpeg_bin: str, ffprobe_bin: str) -> bool:
    return shutil.which(ffmpeg_bin) is not None and shutil.which(ffprobe_bin) is not None


def to_frame(img: PreparedImage, *, jpeg: bool = True) -> Frame:
    if not jpeg:
        return Frame(img.png, "image/png", img.width, img.height, img.sha256)
    with Image.open(io.BytesIO(img.png)) as im:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True)
    return Frame(buf.getvalue(), "image/jpeg", img.width, img.height, img.sha256)


def photo_frames(blobs: list[bytes], *, max_pixels: int, max_edge: int) -> list[Frame]:
    return [to_frame(normalize_image(b, max_pixels=max_pixels, max_edge=max_edge)) for b in blobs]


def looks_like_video(data: bytes) -> bool:
    return sniff(data) in DEMUXERS


def _input_args(demuxer: str, path: Path) -> list[str]:
    return ["-protocol_whitelist", "file", "-f", demuxer, "-i", str(path)]


def _bad_video() -> ApiError:
    return ApiError(422, "VIDEO_UNREADABLE", "無法讀取影片，請改用 MP4/MOV 重新錄製或上傳照片。")


def _sandbox_unavailable() -> ApiError:
    return ApiError(503, "VIDEO_SANDBOX_UNAVAILABLE", "此伺服器的影片處理隔離環境未就緒，請改上傳多張照片。")


def _contained(cmd: list[str], work: Path, deny_read: list[Path] | None = None) -> list[str]:
    """macOS: the same per-run Seatbelt profile as Blender (no network, no reads of
    home/repo/data/other temp files, writes only in ``work``). Linux: fresh user/PID/
    mount/network namespaces with their own /proc (:mod:`app.security.linux_sandbox`,
    policy ``LINUX_SANDBOX``), so the tool cannot see the API process at all."""
    if linux_sandbox.is_linux():
        try:
            return linux_sandbox.contain(cmd, work, exe=cmd[0], deny_read=deny_read, label=Path(cmd[0]).name)
        except linux_sandbox.SandboxUnavailable as e:
            raise _sandbox_unavailable() from e
    if sys.platform != "darwin":
        return cmd
    if not Path(SANDBOX_EXEC).is_file():
        raise _bad_video()
    from .blender import sandbox_profile

    return [SANDBOX_EXEC, "-p", sandbox_profile(work, Path(cmd[0]), deny_read), *cmd]


def probe_duration(
    ffprobe_bin: str,
    path: Path,
    demuxer: str = "mov",
    *,
    deny_read: list[Path] | None = None,
    max_pixels: int = 40_000_000,
) -> float:
    cmd = [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "json"]
    cmd += ["-max_pixels", str(max_pixels), *_input_args(demuxer, path)]
    cmd = _contained(cmd, path.parent, deny_read)
    try:
        out = subprocess.run(
            with_limits(cmd, 30, 1024 * 1024, "ffprobe"),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
            env=scrubbed_env(str(path.parent)),
            cwd=path.parent,
        ).stdout
        return float(json.loads(out)["format"]["duration"])
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as e:
        raise _bad_video() from e


def video_frames(
    data: bytes,
    *,
    ffmpeg_bin: str,
    ffprobe_bin: str,
    max_seconds: float,
    count: int,
    max_pixels: int,
    max_edge: int,
    deny_read: list[Path] | None = None,
) -> tuple[list[Frame], float]:
    if not ffmpeg_available(ffmpeg_bin, ffprobe_bin):
        raise ApiError(415, "VIDEO_UNSUPPORTED", "此伺服器未啟用影片處理，請改上傳多張照片。")
    demuxer = DEMUXERS.get(sniff(data) or "")
    if demuxer is None:
        raise _bad_video()
    ffmpeg = shutil.which(ffmpeg_bin) or ffmpeg_bin
    ffprobe = shutil.which(ffprobe_bin) or ffprobe_bin
    with tempfile.TemporaryDirectory(prefix="hb-video-") as tmp:
        tmp = os.path.realpath(tmp)
        src = Path(tmp) / "input.bin"  # server-chosen name, never the upload's filename
        src.write_bytes(data)
        duration = probe_duration(ffprobe, src, demuxer, deny_read=deny_read, max_pixels=max_pixels)
        if not 0 < duration <= max_seconds:
            raise ApiError(413, "VIDEO_TOO_LONG", f"影片長度需在 {max_seconds:g} 秒以內，請剪短後再上傳。")
        rate = count / duration
        try:
            cmd = [
                ffmpeg,
                "-v",
                "error",
                "-nostdin",
                "-max_pixels",
                str(max_pixels),
                *_input_args(demuxer, src),
            ]
            cmd += ["-map", "0:v:0", "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
            cmd += [
                "-vf",
                f"fps={rate:.6f},scale='min({max_edge},iw)':'min({max_edge},ih)'"
                ":force_original_aspect_ratio=decrease",
                "-frames:v",
                str(count),
            ]
            cmd += ["-fflags", "+bitexact", "-flags:v", "+bitexact", str(Path(tmp) / "f%03d.png")]
            cmd = _contained(cmd, Path(tmp), deny_read)
            subprocess.run(
                with_limits(cmd, 120, 256 * 1024 * 1024, "ffmpeg"),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=120,
                check=True,
                env=scrubbed_env(tmp),
                cwd=tmp,
            )
        except (subprocess.SubprocessError, OSError) as e:
            raise _bad_video() from e
        frames = []
        for i in range(1, count + 1):
            path = Path(tmp) / f"f{i:03d}.png"
            if not path.exists():
                break
            data = read_output(path, max_edge**2 * 8 + 65536)
            if data is None:
                raise _bad_video()
            frames.append(to_frame(normalize_image(data, max_pixels=max_pixels, max_edge=max_edge)))
        if not frames:
            raise _bad_video()
    return frames, duration

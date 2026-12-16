"""Upload intake for reconstruction: photos → frames, short video → keyframes.

Photos go through the same normalisation as floor plans (magic sniffing,
decoded-pixel cap, EXIF orientation, metadata stripped) and are re-encoded as
JPEG for the provider. Videos need ffmpeg/ffprobe (``FFMPEG_BIN``,
``FFPROBE_BIN``); without them only photos are accepted. Keyframes are sampled
evenly over the clip (deterministic), not by scene detection. Nothing is kept
on disk after the job is queued.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from ..errors import ApiError
from ..images import PreparedImage, normalize_image
from .base import Frame

VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm", "video/x-m4v"}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp"}
_VIDEO_MAGIC = (b"ftyp", b"\x1a\x45\xdf\xa3")  # ISO-BMFF (mp4/mov) at offset 4, Matroska/WebM at 0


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
    return data[4:8] == _VIDEO_MAGIC[0] or data.startswith(_VIDEO_MAGIC[1])


def _bad_video() -> ApiError:
    return ApiError(422, "VIDEO_UNREADABLE", "無法讀取影片，請改用 MP4/MOV 重新錄製或上傳照片。")


def probe_duration(ffprobe_bin: str, path: Path) -> float:
    try:
        out = subprocess.run(
            [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
            capture_output=True,
            timeout=30,
            check=True,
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
) -> tuple[list[Frame], float]:
    if not ffmpeg_available(ffmpeg_bin, ffprobe_bin):
        raise ApiError(415, "VIDEO_UNSUPPORTED", "此伺服器未啟用影片處理，請改上傳多張照片。")
    if not looks_like_video(data):
        raise _bad_video()
    with tempfile.TemporaryDirectory(prefix="hb-video-") as tmp:
        src = Path(tmp) / "input.bin"
        src.write_bytes(data)
        duration = probe_duration(ffprobe_bin, src)
        if not 0 < duration <= max_seconds:
            raise ApiError(413, "VIDEO_TOO_LONG", f"影片長度需在 {max_seconds:g} 秒以內，請剪短後再上傳。")
        rate = count / duration
        try:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-v",
                    "error",
                    "-nostdin",
                    "-i",
                    str(src),
                    "-vf",
                    f"fps={rate:.6f},scale='min({max_edge},iw)':-2",
                    "-frames:v",
                    str(count),
                    str(Path(tmp) / "f%03d.png"),
                ],
                capture_output=True,
                timeout=120,
                check=True,
            )
        except (subprocess.SubprocessError, OSError) as e:
            raise _bad_video() from e
        files = sorted(Path(tmp).glob("f*.png"))
        if not files:
            raise _bad_video()
        frames = photo_frames([f.read_bytes() for f in files], max_pixels=max_pixels, max_edge=max_edge)
    return frames, duration

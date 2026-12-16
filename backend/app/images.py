"""Upload normalisation: one raster used for display, inference and calibration.

sniff magic → header-only size check (decoded-pixel cap) → single frame →
EXIF orientation → flatten alpha on white → RGB → downscale to ``max_edge`` →
re-encode PNG without metadata. The SHA-256 is over decoded pixels, so it is
stable across re-encodes and independent of the uploaded container.
"""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

MAGIC = {
    b"\x89PNG\r\n\x1a\n": "png",
    b"\xff\xd8\xff": "jpeg",
}
ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp"}


class ImageRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PreparedImage:
    png: bytes
    width: int
    height: int
    sha256: str


def sniff(data: bytes) -> str | None:
    for magic, kind in MAGIC.items():
        if data.startswith(magic):
            return kind
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def pixel_sha256(img: Image.Image) -> str:
    h = hashlib.sha256(f"{img.width}x{img.height}:{img.mode}:".encode())
    h.update(img.tobytes())
    return h.hexdigest()


def normalize_image(data: bytes, *, max_pixels: int, max_edge: int) -> PreparedImage:
    kind = sniff(data)
    if kind is None:
        raise ImageRejected("UNSUPPORTED_TYPE", "僅支援 PNG、JPEG 或 WebP 圖片。")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > max_pixels:
                raise ImageRejected("IMAGE_TOO_LARGE", "圖片解析度過高，請縮小後再上傳。")
            if getattr(img, "n_frames", 1) > 1:
                raise ImageRejected("MULTI_FRAME", "不支援動態或多頁圖片，請上傳單張平面圖。")
            img.load()
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        raise ImageRejected("IMAGE_TOO_LARGE", "圖片解析度過高，請縮小後再上傳。") from e
    except Exception as e:
        raise ImageRejected("IMAGE_UNREADABLE", "圖片檔案無法讀取，請重新匯出後再上傳。") from e

    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, rgba)
    img = img.convert("RGB")
    if max(img.size) > max_edge:
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    clean.save(buf, format="PNG")
    return PreparedImage(
        png=buf.getvalue(), width=clean.width, height=clean.height, sha256=pixel_sha256(clean)
    )

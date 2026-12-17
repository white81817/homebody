"""Content sniffing by magic bytes. Extensions and ``Content-Type`` are never
trusted for the decision about which parser runs."""

from __future__ import annotations

_OBJ_KEYWORDS = frozenset(b"v vn vt vp f l o g s mtllib usemtl".split())


def sniff(data: bytes) -> str | None:
    """Return one of png, jpeg, webp, mp4 (ISO-BMFF/QuickTime), webm (Matroska),
    glb, zip, blend, json, obj — or None."""
    head = data[:64]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if head.startswith(b"glTF"):
        return "glb"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"BLENDER") or head.startswith(b"\x1f\x8b") or head.startswith(b"\x28\xb5\x2f\xfd"):
        # .blend (raw, gzip- or zstd-compressed): never accepted or opened.
        return "blend" if head.startswith(b"BLENDER") else "compressed"
    if looks_like_json(data):
        return "json"
    if looks_like_obj(data):
        return "obj"
    return None


def looks_like_json(data: bytes) -> bool:
    return data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"{"


def looks_like_obj(data: bytes, sample_lines: int = 200) -> bool:
    """Plain-text Wavefront OBJ: UTF-8/ASCII, every sampled line a known keyword, ≥ 1 vertex."""
    sample = data[: 256 * 1024]
    if b"\0" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        # A cut through a multi-byte character at the sample edge is fine.
        try:
            sample[:-4].decode("utf-8")
        except UnicodeDecodeError:
            return False
    lines = sample.splitlines()[:sample_lines]
    if len(sample) == 256 * 1024 and lines:
        lines = lines[:-1]  # last line may be truncated
    return any(line.lstrip().startswith(b"v ") for line in lines) and all(
        not line.strip() or line.lstrip().startswith(b"#") or line.split(None, 1)[0] in _OBJ_KEYWORDS
        for line in lines
    )

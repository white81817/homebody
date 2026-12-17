"""Defensive, in-memory reading of untrusted ZIP archives (USDZ).

Never extracts to disk and never uses archive member names as paths. Rejects:
too many entries, path traversal or absolute names, symlinks and special files,
encrypted entries, unknown compression, oversized or high-ratio entries (zip
bombs). Member reads are streamed and capped, so a forged ``file_size`` header
cannot cause an unbounded inflate.
"""

from __future__ import annotations

import io
import stat
import zipfile
import zlib
from collections.abc import Iterator

MAX_ENTRIES = 1000
MAX_TOTAL_UNCOMPRESSED = 512 * 1024 * 1024  # declared sizes; USDZ meshes/textures are stored, not read
MAX_RATIO = 100
MAX_READ = 4 * 1024 * 1024


class UnsafeArchive(ValueError):
    pass


def _check_name(name: str) -> None:
    if (
        not name
        or "\0" in name
        or "\\" in name
        or name.startswith("/")
        or (len(name) > 1 and name[1] == ":")
        or any(part == ".." for part in name.split("/"))
        or len(name) > 512
    ):
        raise UnsafeArchive("unsafe member name")


def safe_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise UnsafeArchive("too many entries")
    total = 0
    for info in infos:
        _check_name(info.orig_filename)
        ftype = stat.S_IFMT((info.external_attr >> 16) & 0xFFFF)
        if info.create_system == 3 and ftype and ftype not in (stat.S_IFREG, stat.S_IFDIR):
            raise UnsafeArchive("symlink or special file")
        if info.flag_bits & 0x1:
            raise UnsafeArchive("encrypted entry")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise UnsafeArchive("unsupported compression")
        if info.file_size > info.compress_size * MAX_RATIO + 1024:
            raise UnsafeArchive("compression ratio too high")
        total += info.file_size
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise UnsafeArchive("archive too large when uncompressed")
    return infos


def read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int = MAX_READ) -> bytes:
    if info.file_size > limit:
        raise UnsafeArchive("member too large")
    buf = io.BytesIO()
    try:
        with archive.open(info) as f:
            while chunk := f.read(64 * 1024):
                buf.write(chunk)
                if buf.tell() > limit or buf.tell() > info.compress_size * MAX_RATIO + 1024:
                    raise UnsafeArchive("member inflates beyond its declared size")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError) as e:
        raise UnsafeArchive("corrupt member") from e
    return buf.getvalue()


def json_members(data: bytes, *, max_members: int = 32, max_total: int = MAX_READ) -> Iterator[bytes]:
    """Yield the bytes of ``*.json`` members of a ZIP (in archive order), all checks applied."""
    # ZipFile builds all ZipInfo objects before infolist() can enforce MAX_ENTRIES.
    if data.count(zipfile.stringCentralDir) > MAX_ENTRIES:
        raise UnsafeArchive("too many directory entries")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, OSError, EOFError, NotImplementedError) as e:
        raise UnsafeArchive("not a zip archive") from e
    with archive:
        members = [
            i for i in safe_members(archive) if i.filename.lower().endswith(".json") and not i.is_dir()
        ]
        if len(members) > max_members or sum(i.file_size for i in members) > max_total:
            raise UnsafeArchive("too much embedded data")
        read = 0
        for info in members:
            blob = read_member(archive, info, max_total - read)
            read += len(blob)
            yield blob

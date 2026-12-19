"""Upload hardening: magic-byte dispatch, .blend refusal, safe ZIP (USDZ)
handling, GLB/OBJ/JSON parser bounds with malformed and fuzzed inputs."""

from __future__ import annotations

import io
import json
import random
import struct
import zipfile

import pytest
from apiutil import client_for, make_settings, new_project, png_bytes, upload
from conftest import FIXTURES

from app.errors import ApiError
from app.plan.schema import empty_plan
from app.scans import import_scan
from app.security import safezip
from app.security.sniff import sniff

BOX = (FIXTURES / "box.glb").read_bytes()
ROOM = (FIXTURES / "roomplan_2r.json").read_bytes()
NOW = "2026-12-17T00:00:00.000000Z"


def plan():
    return empty_plan("p" * 22, "t", NOW)


def glb_parts(data: bytes = BOX) -> tuple[dict, bytes]:
    n = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20 : 20 + n]), data[28 + n :]


def build_glb(doc: dict, binary: bytes) -> bytes:
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    total = 12 + 8 + len(j) + 8 + len(binary)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(j), b"JSON")
        + j
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )


def outcome(data: bytes) -> str:
    """Only two outcomes are allowed for any input: a plan, or the 422 INVALID_SCAN / 415 envelope."""
    try:
        import_scan(data, plan(), NOW)
        return "ok"
    except ApiError as e:
        assert e.status in (415, 422) and e.code in (
            "INVALID_SCAN",
            "SCAN_UNSUPPORTED",
            "BLEND_NOT_ACCEPTED",
        ), e.code
        return e.code


# --- sniffing ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (png_bytes(4, 4), "png"),
        (png_bytes(4, 4, fmt="JPEG"), "jpeg"),
        (png_bytes(4, 4, fmt="WEBP"), "webp"),
        (b"\x00\x00\x00\x18ftypisom" + b"\0" * 8, "mp4"),
        (b"\x1a\x45\xdf\xa3" + b"\0" * 8, "webm"),
        (BOX, "glb"),
        (b"PK\x03\x04rest", "zip"),
        (b"BLENDER-v402REND", "blend"),
        (b"\x1f\x8b\x08\x00", "compressed"),
        (b"\x28\xb5\x2f\xfd", "compressed"),
        (b'\xef\xbb\xbf {"walls": []}', "json"),
        (b"# obj\nv 0 0 0\nv 1 0 0\nf 1 2 1\n", "obj"),
        (b"<svg onload=alert(1)>", None),
        (b"<!doctype html><script>", None),
        (b"#!/bin/sh\nrm -rf /\n", None),
        (b"", None),
    ],
)
def test_sniff_by_magic_bytes(data, kind):
    assert sniff(data) == kind


def test_extension_and_content_type_are_not_trusted(tmp_path):
    with client_for(make_settings(tmp_path)) as c:
        pid, h = new_project(c)
        # PNG bytes labelled JPEG: decoded as what they are.
        assert upload(c, pid, h, png_bytes(40, 30), "image/jpeg").status_code == 200
        # HTML/SVG labelled as an image: rejected by sniffing.
        for bad in (
            b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'/>",
            b"<html><script>x</script>",
        ):
            r = upload(c, pid, h, bad, "image/png")
            assert r.status_code == 415 and r.json()["error"]["code"] == "UNSUPPORTED_TYPE"
        # A RoomPlan JSON labelled as GLB is parsed as JSON (magic decides), and vice versa.
        url = f"/api/projects/{pid}/scan"
        r = c.post(url, headers={**h, "Content-Type": "model/gltf-binary"}, content=ROOM)
        assert r.status_code == 200 and r.json()["plan"]["scan"]["format"] == "roomplan"
        r = c.post(url, headers={**h, "Content-Type": "application/json"}, content=BOX)
        assert r.status_code == 200 and r.json()["plan"]["scan"]["format"] == "glb"


@pytest.mark.parametrize(
    "data",
    [b"BLENDER-v402RENDH" + b"\0" * 64, b"BLENDER_v300" + b"\0" * 32, b"\x1f\x8b\x08\x00" + b"\0" * 32],
)
def test_blend_files_are_never_accepted(tmp_path, data):
    with client_for(make_settings(tmp_path)) as c:
        pid, h = new_project(c)
        for ctype in ("application/octet-stream", "application/zip", "model/obj"):
            r = c.post(f"/api/projects/{pid}/scan", headers={**h, "Content-Type": ctype}, content=data)
            assert r.status_code == 415 and r.json()["error"]["code"] == "BLEND_NOT_ACCEPTED"
        files = [("files", ("room.blend", data, "application/octet-stream"))]
        r = c.post(f"/api/projects/{pid}/reconstructions", headers=h, files=files)
        assert r.status_code in (415, 422)
        assert c.get(f"/api/projects/{pid}", headers=h).json()["version"] == 1


# --- ZIP / USDZ -------------------------------------------------------------------


def make_zip(entries, *, compression=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for item in entries:
            if isinstance(item, zipfile.ZipInfo):
                z.writestr(item, b"target")
            else:
                name, data = item
                z.writestr(name, data)
    return buf.getvalue()


def symlink(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o120777 << 16
    return info


@pytest.mark.parametrize(
    ("entries", "why"),
    [
        ([("../../etc/CapturedRoom.json", ROOM)], "traversal"),
        ([("/abs/CapturedRoom.json", ROOM)], "absolute"),
        ([("C:/x/CapturedRoom.json", ROOM)], "drive"),
        ([("a\\..\\CapturedRoom.json", ROOM)], "backslash"),
        ([symlink("CapturedRoom.json")], "symlink"),
        ([(f"f{i}.txt", b"") for i in range(safezip.MAX_ENTRIES + 1)], "entries"),
        ([("bomb.json", b"{" + b" " * 5_000_000 + b"}")], "ratio"),
    ],
)
def test_unsafe_archives_are_rejected(entries, why):
    data = make_zip(entries)
    with pytest.raises(safezip.UnsafeArchive):
        list(safezip.json_members(data))
    assert outcome(data) in ("INVALID_SCAN", "SCAN_UNSUPPORTED"), why


def test_zip_member_lying_about_its_size_is_capped():
    data = bytearray(make_zip([("CapturedRoom.json", ROOM)]))
    # Forge the central directory's uncompressed size down to 10 bytes.
    cd = data.rindex(b"PK\x01\x02")
    struct.pack_into("<I", data, cd + 24, 10)
    with pytest.raises(safezip.UnsafeArchive):
        list(safezip.json_members(bytes(data)))


def test_zip_total_declared_size_and_encrypted_entries():
    with pytest.raises(safezip.UnsafeArchive):
        archive = zipfile.ZipFile(io.BytesIO(make_zip([("a.json", b"{}")])))
        archive.infolist()[0].flag_bits |= 0x1
        safezip.safe_members(archive)
    stored = make_zip([(f"t{i}.bin", b"\0" * 1024) for i in range(3)], compression=zipfile.ZIP_STORED)
    archive = zipfile.ZipFile(io.BytesIO(stored))
    for info in archive.infolist():
        info.file_size = info.compress_size = safezip.MAX_TOTAL_UNCOMPRESSED // 2
    with pytest.raises(safezip.UnsafeArchive, match="uncompressed"):
        safezip.safe_members(archive)


def test_usdz_is_never_extracted_to_disk(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(zipfile.ZipFile, "extract", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(zipfile.ZipFile, "extractall", lambda *a, **k: calls.append(a))
    data = make_zip([("model.usdc", b"usd"), ("data/CapturedRoom.json", ROOM)])
    assert outcome(data) == "ok" and calls == []


# --- GLB parser bounds --------------------------------------------------------------


def mutate(path: list, value) -> bytes:
    doc, binary = glb_parts()
    target = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return build_glb(doc, binary)


@pytest.mark.parametrize(
    "data",
    [
        mutate(["accessors", 0, "count"], 2**32 - 1),
        mutate(["accessors", 1, "count"], 10**9),
        mutate(["accessors", 0, "count"], -1),
        mutate(["accessors", 0, "count"], 1.5),
        mutate(["accessors", 0, "bufferView"], 7),
        mutate(["accessors", 0, "componentType"], 5130),
        mutate(["accessors", 0, "byteOffset"], 2**31),
        mutate(["bufferViews", 1, "byteOffset"], 160),
        mutate(["bufferViews", 0, "byteStride"], 0),
        mutate(["bufferViews", 0, "byteLength"], 2**32 - 1),
        mutate(["buffers", 0, "byteLength"], 10**8),
        mutate(["buffers", 0, "uri"], "file:///etc/passwd"),
        mutate(["buffers"], [{"byteLength": 168}, {"byteLength": 1, "uri": "http://169.254.169.254/"}]),
        mutate(["nodes", 1, "matrix"], [float("nan")] * 16),
        mutate(["nodes", 1, "scale"], ["x", 1, 1]),
        mutate(["nodes", 1, "children"], [1]),
        mutate(["nodes", 0, "children"], [99]),
        mutate(["scene"], 5),
        mutate(["extensionsRequired"], ["KHR_draco_mesh_compression"]),
        mutate(["meshes", 0, "primitives", 0, "mode"], 1),
        mutate(["accessors", 0, "sparse"], {"count": 1}),
        mutate(["asset", "version"], "1.0"),
    ],
)
def test_malformed_glb_is_rejected(data):
    assert outcome(data) == "INVALID_SCAN"


def test_glb_indices_out_of_range_and_header_lies():
    doc, binary = glb_parts()
    bad = bytearray(binary)
    struct.pack_into("<H", bad, 96, 60000)  # first index points far past the 8 vertices
    assert outcome(build_glb(doc, bytes(bad))) == "INVALID_SCAN"
    data = bytearray(BOX)
    struct.pack_into("<I", data, 12, 2**32 - 1)  # JSON chunk length
    assert outcome(bytes(data)) == "INVALID_SCAN"
    data = bytearray(BOX)
    struct.pack_into("<I", data, 8, 10)  # total length
    assert outcome(bytes(data)) == "INVALID_SCAN"
    deep = {"nodes": [{"children": [i + 1]} for i in range(200)] + [{"mesh": 0}]}
    doc2 = {**doc, **deep, "scenes": [{"nodes": [0]}]}
    assert outcome(build_glb(doc2, binary)) == "INVALID_SCAN"  # depth > 64


def test_glb_fuzz_truncation_and_bit_flips():
    for n in range(0, len(BOX), 7):
        outcome(BOX[:n])
    rng = random.Random(20261217)
    for _ in range(400):
        data = bytearray(BOX)
        for _ in range(rng.randint(1, 6)):
            data[rng.randrange(len(data))] = rng.randrange(256)
        outcome(bytes(data))


# --- OBJ / JSON ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "data",
    [
        b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 99999999\n",
        b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 -5\n",
        b"v nan 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        b"v 1e400 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        b"mtllib ../../etc/passwd\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        b"v 0 0 0\n" * 10 + b"f " + b"1 " * 100_000 + b"\n",
    ],
)
def test_malformed_obj_is_rejected(data):
    assert outcome(data) == "INVALID_SCAN"


def test_roomplan_json_bombs():
    assert outcome(b"{" + b'"a":[' * 100_000 + b"]" * 100_000 + b"}") == "INVALID_SCAN"
    assert (
        outcome(json.dumps({"walls": [{"dimensions": [1e308, 1e308, 1e308]}] * 3}).encode()) == "INVALID_SCAN"
    )
    rng = random.Random(7)
    for _ in range(200):
        data = bytearray(ROOM)
        for _ in range(rng.randint(1, 4)):
            data[rng.randrange(len(data))] = rng.randrange(32, 127)
        outcome(bytes(data))


def test_decompression_bomb_png_is_rejected_before_decoding(tmp_path):
    import zlib

    w = h = 30_000  # 900 Mpx declared, a few KB on the wire
    raw = zlib.compress(b"\0" * (w + 1) * 64, 9)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    with client_for(make_settings(tmp_path)) as c:
        pid, hd = new_project(c)
        r = upload(c, pid, hd, data, "image/png")
        assert r.status_code == 413 and r.json()["error"]["code"] == "IMAGE_TOO_LARGE"

"""Generate a 4 x 3 m, 2.7 m tall synthetic GLB from an indexed unit cube."""

import json
import struct
from pathlib import Path


def box_glb() -> bytes:
    vertices = [(x, y, z) for y in (0, 1) for x, z in [(0, 0), (1, 0), (1, 1), (0, 1)]]
    quads = [(0, 1, 2, 3), (7, 6, 5, 4)]
    for i in range(4):
        j = (i + 1) % 4
        quads.append((i, i + 4, j + 4, j))
    indices = [i for a, b, c, d in quads for i in (a, b, c, a, c, d)]
    binary = b"".join(struct.pack("<3f", *v) for v in vertices) + struct.pack("<36H", *indices)
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"translation": [-2, -1, -1.5], "children": [1]}, {"scale": [4, 2.7, 3], "mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [{"buffer": 0, "byteLength": 96}, {"buffer": 0, "byteOffset": 96, "byteLength": 72}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 8,
                "type": "VEC3",
                "min": [0, 0, 0],
                "max": [1, 1, 1],
            },
            {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
    }
    metadata = json.dumps(doc, separators=(",", ":")).encode()
    metadata += b" " * (-len(metadata) % 4)
    chunks = (
        struct.pack("<I4s", len(metadata), b"JSON")
        + metadata
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
    return struct.pack("<4sII", b"glTF", 2, len(chunks) + 12) + chunks


if __name__ == "__main__":
    (Path(__file__).resolve().parents[1] / "fixtures" / "box.glb").write_bytes(box_glb())

import json
import struct
from dataclasses import dataclass

import numpy as np


@dataclass
class NormalizedGlb:
    glb_bytes: bytes
    vertex_count: int
    original_bounds_m: tuple
    normalized_size_m: tuple


def _pack(doc, data):
    raw = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    raw += b" " * (-len(raw) % 4)
    data += b"\0" * (-len(data) % 4)
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(raw) + len(data), len(raw), b"JSON")
        + raw
        + struct.pack("<I4s", len(data), b"BIN\0")
        + data
    )


def _matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], dtype=float).reshape(4, 4).T
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    m = np.eye(4)
    m[:3, :3] = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    ) * node.get("scale", [1, 1, 1])
    m[:3, 3] = node.get("translation", [0, 0, 0])
    return m


def normalize_glb(glb_bytes, width_m, height_m, depth_m):
    b = glb_bytes
    if len(b) < 28 or struct.unpack_from("<4sII", b) != (b"glTF", 2, len(b)):
        raise ValueError("Invalid GLB")
    n, t = struct.unpack_from("<I4s", b, 12)
    if t != b"JSON" or n % 4 or n + 28 > len(b):
        raise ValueError("Invalid JSON chunk")
    size, t = struct.unpack_from("<I4s", b, 20 + n)
    if t != b"BIN\0" or size % 4 or n + 28 + size != len(b):
        raise ValueError("Invalid BIN chunk")
    doc = json.loads(b[20 : 20 + n])
    if doc["asset"]["version"] != "2.0" or any(
        "uri" in a for k in ("buffers", "images") for a in doc.get(k, [])
    ):
        raise ValueError("Expected embedded glTF 2.0")
    data = b[28 + n :]
    scene = doc["scenes"][doc.get("scene", 0)]
    low = np.full(3, np.inf)
    high = -low
    count = 0
    seen = set()
    stack = [(i, np.eye(4)) for i in scene["nodes"]]
    while stack:
        i, parent = stack.pop()
        if i in seen:
            raise ValueError("Invalid scene tree")
        seen.add(i)
        node = doc["nodes"][i]
        m = parent @ _matrix(node)
        stack.extend((child, m) for child in node.get("children", []))
        if "mesh" not in node:
            continue
        for p in doc["meshes"][node["mesh"]]["primitives"]:
            a = doc["accessors"][p["attributes"]["POSITION"]]
            v = doc["bufferViews"][a["bufferView"]]
            stride = v.get("byteStride", 12)
            off = a.get("byteOffset", 0)
            num = a["count"]
            if (
                a["type"] != "VEC3"
                or a["componentType"] != 5126
                or "sparse" in a
                or v["buffer"] != 0
                or stride < 12
                or off < 0
                or num < 1
                or off + (num - 1) * stride + 12 > v["byteLength"]
            ):
                raise ValueError("Invalid POSITION")
            xyz = np.ndarray((num, 3), "<f4", data, v.get("byteOffset", 0) + off, (stride, 4))
            count += num
            for start in range(0, num, 65536):
                pts = xyz[start : start + 65536] @ m[:3, :3].T + m[:3, 3]
                low = np.minimum(low, pts.min(axis=0))
                high = np.maximum(high, pts.max(axis=0))
    target = np.array([width_m, height_m, depth_m])
    if not (np.isfinite([low, high, target]).all() and (high > low).all() and (target > 0).all()):
        raise ValueError("Invalid bounds")
    scale = target / (high - low)
    pivot = (low + high) / 2
    pivot[1] = low[1]
    doc["nodes"].append(
        dict(children=scene["nodes"], scale=scale.tolist(), translation=(-pivot * scale).tolist())
    )
    scene["nodes"] = [len(doc["nodes"]) - 1]
    return NormalizedGlb(
        _pack(doc, data), count, (tuple(low.tolist()), tuple(high.tolist())), tuple(target.tolist())
    )


def make_mock_glb(width_m, height_m, depth_m, color_hex="#c8b8a6"):
    # Upholstered chair with a broad seat, backrest and four inset legs.
    verts = []
    for x, y, z, w, h, d in [
        (0, 0.43, 0, 1, 0.18, 1),
        (0, 0.76, -0.42, 1, 0.48, 0.16),
        *((x, 0.17, z, 0.11, 0.34, 0.11) for x in (-0.38, 0.38) for z in (-0.38, 0.38)),
    ]:
        for axis in range(3):
            for sign in [-1, 1]:
                for u, v in [(-1, -1), (1, -1), (1, 1), (-1, -1), (1, 1), (-1, 1)]:
                    verts.append(
                        ([x, y, z] + np.roll([sign, u, sign * v], axis) * np.array([w, h, d]) / 2)
                        * [width_m, height_m, depth_m]
                    )
    pos = np.array(verts, dtype="<f4")
    rgb = [(c / 255) ** 2.2 for c in bytes.fromhex(color_hex[1:])]
    return _pack(
        {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
            "materials": [
                {
                    "pbrMetallicRoughness": {
                        "baseColorFactor": [*rgb, 1],
                        "metallicFactor": 0,
                        "roughnessFactor": 0.8,
                    }
                }
            ],
            "buffers": [{"byteLength": pos.nbytes}],
            "bufferViews": [{"buffer": 0, "byteLength": pos.nbytes}],
            "accessors": [
                {
                    "bufferView": 0,
                    "componentType": 5126,
                    "count": len(pos),
                    "type": "VEC3",
                    "min": pos.min(0).tolist(),
                    "max": pos.max(0).tolist(),
                }
            ],
        },
        pos.tobytes(),
    )

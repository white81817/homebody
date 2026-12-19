"""Bounded triangle readers and a single-storey, orthogonal slice heuristic."""

import io
import json
import math
import struct
from collections import defaultdict

import numpy as np

from ..plan.rectify import WorkWall

MAX_ELEMENTS = 1_200_000


def _uint(n):
    if type(n) is not int or not 0 <= n <= 2**32 - 1:
        raise ValueError("invalid index or size")
    return n


def _node_matrix(node):
    if "matrix" in node:
        m = np.asarray(node["matrix"], dtype=float).reshape((4, 4), order="F")
    else:
        m = np.eye(4)
        x, y, z, w = map(float, node.get("rotation", [0, 0, 0, 1]))
        if not math.isclose(math.hypot(x, y, z, w), 1, abs_tol=1e-4):
            raise ValueError("invalid quaternion")
        m[:3, :3] = [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
        m[:3, :3] *= node.get("scale", [1, 1, 1])
        m[:3, 3] = node.get("translation", [0, 0, 0])
    if not np.isfinite(m).all() or list(m[3]) != [0, 0, 0, 1]:
        raise ValueError("invalid matrix")
    return m


def glb_triangles(data: bytes) -> np.ndarray:
    """glTF 2, one embedded buffer, float positions and optional unsigned indices."""
    magic, version, total, length, tag = struct.unpack_from("<4sIII4s", data)
    if (magic, version, total, tag) != (b"glTF", 2, len(data), b"JSON") or length > 2 * 1024 * 1024:
        raise ValueError("invalid GLB header")
    doc = json.loads(data[20 : 20 + length])
    size, tag = struct.unpack_from("<I4s", data, 20 + length)
    buf = memoryview(data)[28 + length :]
    (buffer,) = doc["buffers"]
    used = _uint(buffer["byteLength"])
    if (
        tag != b"BIN\0"
        or len(buf) != size
        or not 0 <= size - used <= 3
        or "uri" in buffer
        or doc["asset"]["version"] != "2.0"
        or doc.get("extensionsRequired")
    ):
        raise ValueError("unsupported GLB")
    # Generated models can also reach the browser. Bound ancillary accessors
    # even when the slice reader only consumes positions and indices.
    if sum(_uint(a["count"]) for a in doc["accessors"]) > MAX_ELEMENTS * 8:
        raise ValueError("too many accessor elements")
    if any("uri" in image for image in doc.get("images", [])):
        raise ValueError("external texture")
    budget = MAX_ELEMENTS * 2

    def read(index, *, positions=False):
        nonlocal budget
        a = doc["accessors"][_uint(index)]
        v = doc["bufferViews"][_uint(a["bufferView"])]
        count = _uint(a["count"])
        budget -= count
        if (
            budget < 0
            or not count
            or "sparse" in a
            or v["buffer"] != 0
            or a["type"] != ("VEC3" if positions else "SCALAR")
        ):
            raise ValueError("unsupported accessor")
        types = {5126: "<f4"} if positions else {5121: "u1", 5123: "<u2", 5125: "<u4"}
        dtype = np.dtype(types[a["componentType"]])
        columns = 3 if positions else 1
        width = columns * dtype.itemsize
        stride = _uint(v.get("byteStride", width))
        offset = _uint(a.get("byteOffset", 0))
        start = _uint(v.get("byteOffset", 0))
        span = _uint(v["byteLength"])
        if not width <= stride <= 252 or offset + (count - 1) * stride + width > span or start + span > used:
            raise ValueError("invalid buffer range")
        return np.ndarray((count, columns), dtype, buf, start + offset, (stride, dtype.itemsize))

    nodes = doc["nodes"]
    scene = doc["scenes"][_uint(doc.get("scene", 0))]
    seen = set()
    triangles = []

    def visit(i, parent, depth):
        i = _uint(i)
        if depth > 64 or i in seen or len(seen) >= 4096:
            raise ValueError("invalid scene graph")
        seen.add(i)
        node = nodes[i]
        m = parent @ _node_matrix(node)
        if "mesh" in node:
            for prim in doc["meshes"][_uint(node["mesh"])]["primitives"]:
                if prim.get("mode", 4) != 4 or len(triangles) >= 4096:
                    raise ValueError("expected triangle list")
                pts = read(prim["attributes"]["POSITION"], positions=True)
                if "indices" in prim:
                    pts = pts[read(prim["indices"]).ravel()]
                world = pts @ m[:3, :3].T + m[:3, 3]
                triangles.append(world.reshape(-1, 3, 3))
        for child in node.get("children", []):
            visit(child, m, depth + 1)

    with np.errstate(all="raise"):
        for i in scene["nodes"]:
            visit(i, np.eye(4), 0)
    return np.concatenate(triangles)


def obj_triangles(data: bytes) -> np.ndarray:
    """Plain OBJ in metres, y up. Never resolve material or texture references."""
    vertices, faces = [], []
    for line in io.BytesIO(data):
        if len(line) > 8192:
            raise ValueError("long OBJ line")
        tokens = line.partition(b"#")[0].split()
        if not tokens:
            continue
        if tokens[0] == b"v":
            x, y, z = map(float, tokens[1:4])
            vertices.append((x, y, z))
        elif tokens[0] == b"f":
            indices = []
            for token in tokens[1:]:
                i = int(token.split(b"/", 1)[0])
                if i == 0 or abs(i) > len(vertices):
                    raise ValueError("invalid OBJ index")
                indices.append(i - 1 if i > 0 else len(vertices) + i)
            faces.extend((indices[0], indices[j - 1], indices[j]) for j in range(2, len(indices)))
        if len(vertices) > 400_000 or len(faces) > 400_000:
            raise ValueError("large OBJ")
    return np.asarray(vertices)[np.asarray(faces)]


def slice_walls(triangles: np.ndarray) -> tuple[list[WorkWall], int]:
    if not np.isfinite(triangles).all() or np.abs(triangles).max() > 1000:
        raise ValueError("invalid position")
    y = triangles[:, :, 1]
    level = y.min() + 1.2
    height = round(float(np.ptp(y)) * 1000)
    if not 1500 <= height <= 6000:
        raise ValueError("expected one storey in metres")
    # Exactly two edges cross per straddling triangle (half-open interval).
    cut = triangles[(y.min(axis=1) <= level) & (level < y.max(axis=1))]
    end = np.roll(cut, -1, axis=1)
    crosses = (cut[:, :, 1] <= level) != (end[:, :, 1] <= level)
    a, b = cut[crosses], end[crosses]
    t = (level - a[:, 1]) / (b[:, 1] - a[:, 1])
    segments = (a + (b - a) * t[:, None])[:, [0, 2]].reshape(-1, 2, 2) * 1000
    if not 0 < len(segments) <= 100_000:
        raise ValueError("empty or too complex slice")

    # Group by axis and a 50 mm station, joining short triangle fragments before
    # applying a minimum wall run. Suppress small objects and isolated noise.
    runs = defaultdict(list)
    for a, b in segments:
        axis = int(abs(b[1] - a[1]) > abs(b[0] - a[0]))
        other = 1 - axis
        lo, hi = sorted((float(a[axis]), float(b[axis])))
        if hi - lo < 1 or abs(a[other] - b[other]) > max(5, (hi - lo) * 0.12):
            continue
        station = round(float(a[other] + b[other]) / 100) * 50
        runs[axis, station].append((lo, hi))
    lines = []
    for (axis, station), intervals in runs.items():
        merged = []
        for lo, hi in sorted(intervals):
            if merged and lo <= merged[-1][1] + 100:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        for lo, hi in merged:
            if hi - lo >= 600:
                lines.append(((station, lo), (station, hi)) if axis else ((lo, station), (hi, station)))
    if not 3 <= len(lines) <= 300:
        raise ValueError("cannot identify walls")
    x = min(a[0] for a, _ in lines)
    z = min(a[1] for a, _ in lines)
    return [WorkWall((a[0] - x, a[1] - z), (b[0] - x, b[1] - z), 120, "interior") for a, b in lines], height

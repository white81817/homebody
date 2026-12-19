"""Generate the committed sample fixture from ``sample_spec.py``.

Writes to ``backend/fixtures/`` (or ``--out``):
- ``sample_2r2l.png``           a developer-style plan drawing (Chinese labels, mm chains)
- ``sample_2r2l.raw.json``      the RawExtraction a perfect model would return (pixels)
- ``sample_2r2l.expected.json`` the hand-specified PlanV1 the pipeline must produce
- ``mock_index.json``           pixel-SHA-256 → raw file, used by the mock provider

Usage:  .venv/bin/python scripts/gen_sample_plan.py [--out DIR]
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import sample_spec as spec  # noqa: E402

from app.images import normalize_image  # noqa: E402
from app.plan import schema as s  # noqa: E402

FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
]

BASENAME = "sample_2r2l"
FIXED_TIME = "2026-12-17T00:00:00Z"


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    print("warning: no CJK font found; labels will not render correctly", file=sys.stderr)
    return ImageFont.load_default()


def px(p):
    return spec.to_px(p)


# ---------------------------------------------------------------------------
# drawing


def draw_plan() -> Image.Image:
    img = Image.new("RGB", spec.IMAGE_SIZE, "white")
    d = ImageDraw.Draw(img)
    f_room = load_font(24)
    f_small = load_font(15)
    f_dim = load_font(16)
    f_title = load_font(22)

    # walls as filled bands (extended by half thickness to close corners)
    for a, b, t, kind in spec.WALL_RUNS:
        h = t / 2
        x0, y0 = min(a[0], b[0]) - h, min(a[1], b[1]) - h
        x1, y1 = max(a[0], b[0]) + h, max(a[1], b[1]) + h
        p0, p1 = px((x0, y0)), px((x1, y1))
        color = (25, 25, 25) if kind == "exterior" else (70, 70, 70)
        d.rectangle([p0, p1], fill=color)

    thick = {}
    for a, b, t, _ in spec.WALL_RUNS:
        thick[(a, b)] = t

    def host_thickness(oa, ob):
        for a, b, t, _ in spec.WALL_RUNS:
            if a[0] == b[0] == oa[0] == ob[0] or a[1] == b[1] == oa[1] == ob[1]:
                lo = min(a[0] + a[1], b[0] + b[1])
                hi = max(a[0] + a[1], b[0] + b[1])
                if lo <= oa[0] + oa[1] <= hi:
                    return t
        return spec.PART

    for o in spec.OPENINGS:
        a, b = o["a"], o["b"]
        t = host_thickness(a, b)
        horizontal = a[1] == b[1]
        h = t / 2 + 5
        if horizontal:
            x0, x1 = sorted((a[0], b[0]))
            box = [px((x0, a[1] - h)), px((x1, a[1] + h))]
        else:
            y0, y1 = sorted((a[1], b[1]))
            box = [px((a[0] - h, y0)), px((a[0] + h, y1))]
        d.rectangle(box, fill="white")
        typ = o["type"]
        if typ == "window":
            # frame + three lines
            d.rectangle(box, outline=(0, 0, 0), width=1)
            if horizontal:
                ym = px(a)[1]
                d.line([box[0][0], ym, box[1][0], ym], fill=(0, 0, 0), width=1)
            else:
                xm = px(a)[0]
                d.line([xm, box[0][1], xm, box[1][1]], fill=(0, 0, 0), width=1)
        elif typ == "sliding_door":
            q = t / 4
            if horizontal:
                x0, x1 = sorted((a[0], b[0]))
                mid = (x0 + x1) / 2
                d.line([px((x0, a[1] - q)), px((mid + 100, a[1] - q))], fill=(0, 0, 0), width=2)
                d.line([px((mid - 100, a[1] + q)), px((x1, a[1] + q))], fill=(0, 0, 0), width=2)
            else:
                y0, y1 = sorted((a[1], b[1]))
                mid = (y0 + y1) / 2
                d.line([px((a[0] - q, y0)), px((a[0] - q, mid + 100))], fill=(0, 0, 0), width=2)
                d.line([px((a[0] + q, mid - 100)), px((a[0] + q, y1))], fill=(0, 0, 0), width=2)
        elif typ == "door":
            hinge, toward = o["hinge"], o["toward"]
            other = b if hinge == a else a
            width = math.dist(a, b)
            # leaf perpendicular to the wall, toward the swing side
            if horizontal:
                sign = 1 if toward[1] > hinge[1] else -1
                leaf_end = (hinge[0], hinge[1] + sign * width)
            else:
                sign = 1 if toward[0] > hinge[0] else -1
                leaf_end = (hinge[0] + sign * width, hinge[1])
            d.line([px(hinge), px(leaf_end)], fill=(0, 0, 0), width=2)
            r = width / spec.MM_PER_PX
            cx, cy = px(hinge)
            a1 = math.degrees(math.atan2(leaf_end[1] - hinge[1], leaf_end[0] - hinge[0]))
            a2 = math.degrees(math.atan2(other[1] - hinge[1], other[0] - hinge[0]))
            start, end = sorted((a1, a2))
            if end - start > 180:
                start, end = end, start + 360
            d.arc([cx - r, cy - r, cx + r, cy + r], start, end, fill=(0, 0, 0), width=1)
        # "opening": just the gap

    # room labels
    ping = spec.label_ping()
    for name, at in spec.LABELS:
        x, y = px(at)
        d.text((x, y - 6), name, font=f_room, fill=(0, 0, 0), anchor="ms")
        d.text((x, y + 16), f"(約{ping[name]:.1f}坪)", font=f_small, fill=(60, 60, 60), anchor="ms")

    # dimension chains
    for text, a, b, side, off in spec.DIMENSIONS:
        draw_dimension(d, img, text, a, b, side, off, f_dim)

    w, h = spec.IMAGE_SIZE
    d.text((w / 2, h - 28), f"{spec.NAME}　平面配置圖", font=f_title, fill=(0, 0, 0), anchor="ms")
    d.text((w - 30, h - 28), "單位：mm", font=f_small, fill=(0, 0, 0), anchor="rs")
    return img


def dim_px(a, b, side, off):
    pa, pb = px(a), px(b)
    if side == "top":
        y = spec.MARGIN_PX - off
        return (pa[0], y), (pb[0], y)
    if side == "bottom":
        y = spec.MARGIN_PX + 8400 / spec.MM_PER_PX + off
        return (pa[0], y), (pb[0], y)
    x = spec.MARGIN_PX - off
    return (x, pa[1]), (x, pb[1])


def draw_dimension(d, img, text, a, b, side, off, font):
    (x0, y0), (x1, y1) = dim_px(a, b, side, off)
    c = (40, 40, 40)
    d.line([x0, y0, x1, y1], fill=c, width=1)
    for (x, y), (wx, wy) in (((x0, y0), px(a)), ((x1, y1), px(b))):
        # extension line toward the wall, and a 45° tick
        if side in ("top", "bottom"):
            gap = 12 if side == "top" else -12
            d.line([x, y - 6 if side == "top" else y + 6, x, wy - gap * 3], fill=(150, 150, 150))
        else:
            d.line([x - 6, y, wx - 30, y], fill=(150, 150, 150))
        d.line([x - 5, y + 5, x + 5, y - 5], fill=c, width=2)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    if side in ("top", "bottom"):
        d.text((mx, my - 4), text, font=font, fill=(0, 0, 0), anchor="ms")
    else:
        tw = int(d.textlength(text, font=font)) + 8
        tile = Image.new("RGBA", (tw, 24), (255, 255, 255, 0))
        ImageDraw.Draw(tile).text((tw / 2, 18), text, font=font, fill=(0, 0, 0, 255), anchor="ms")
        rot = tile.rotate(90, expand=True)
        img.paste(rot, (int(mx - rot.width + 2), int(my - rot.height / 2)), rot)


# ---------------------------------------------------------------------------
# raw extraction + expected plan


def xy(p):
    q = px(p)
    return {"x": round(q[0], 2), "y": round(q[1], 2)}


def build_raw() -> dict:
    ping = spec.label_ping()
    raw = {
        "units_hint": "unknown",
        "walls": [
            {"a": xy(a), "b": xy(b), "thickness_px": t / spec.MM_PER_PX, "kind": kind}
            for a, b, t, kind in spec.WALL_RUNS
        ],
        "openings": [],
        "rooms": [{"name": name, "label_at": xy(at), "area_ping": ping[name]} for name, at in spec.LABELS],
        "dimensions": [],
        "columns": [],
    }
    for o in spec.OPENINGS:
        item = {"type": o["type"], "a": xy(o["a"]), "b": xy(o["b"])}
        if o.get("label"):
            item["label"] = o["label"]
        if o["type"] == "door":
            item["hinge_at"] = xy(o["hinge"])
            item["swing_toward"] = xy(o["toward"])
        raw["openings"].append(item)
    for text, a, b, side, off in spec.DIMENSIONS:
        pa, pb = dim_px(a, b, side, off)
        raw["dimensions"].append({"text": text, "a": {"x": pa[0], "y": pa[1]}, "b": {"x": pb[0], "y": pb[1]}})
    return raw


def build_expected(image_sha: str, width: int, height: int) -> dict:
    walls = []
    wid = {}
    ordered = sorted(spec.EXPECTED_WALLS, key=lambda w: (w[0][1], w[0][0], w[1][1], w[1][0]))
    for i, (a, b, (kind, t)) in enumerate(ordered):
        walls.append(
            s.Wall(id=f"w{i + 1}", a=s.Pt(x=a[0], y=a[1]), b=s.Pt(x=b[0], y=b[1]), thickness=t, kind=kind)
        )
        wid[(a, b)] = (i, f"w{i + 1}")
    ops = sorted(spec.EXPECTED_OPENINGS, key=lambda o: (wid[o[2]][0], o[3]))
    openings = [
        s.Opening(
            id=f"o{i + 1}",
            wall_id=wid[host][1],
            type=typ,
            offset=off,
            width=w,
            height=h,
            sill=sill,
            swing=s.Swing(hinge=sw[0], side=sw[1]) if sw else None,
            label=label,
            assumed=["height", "sill"],
        )
        for i, (label, typ, host, off, w, h, sill, sw) in enumerate(ops)
    ]
    ping = spec.label_ping()
    anchors = dict(spec.LABELS)
    rooms_src = sorted(
        spec.EXPECTED_ROOMS,
        key=lambda r: (anchors[r[0].split("/")[0]][1], anchors[r[0].split("/")[0]][0]),
    )
    rooms = []
    for i, (name, typ, poly) in enumerate(rooms_src):
        first = name.split("/")[0]
        area = round(sum(ping[n] for n in name.split("/")), 2)
        rooms.append(
            s.Room(
                id=f"r{i + 1}",
                name=name,
                type=typ,
                polygon=[s.Pt(x=x, y=y) for x, y in poly],
                label_at=s.Pt(x=anchors[first][0], y=anchors[first][1]),
                area_ping=area,
            )
        )
    plan = s.PlanV1(
        id=spec.PLAN_ID,
        name=spec.NAME,
        source=s.Source(
            image_id="sample",
            width_px=width,
            height_px=height,
            transform=s.Transform(
                mm_per_px=spec.MM_PER_PX,
                origin_px=s.PxPoint(x=spec.MARGIN_PX, y=spec.MARGIN_PX),
            ),
            scale_method="dimension_text",
            scale_confidence=0.95,
        ),
        walls=walls,
        openings=openings,
        rooms=rooms,
        extraction=s.Extraction(
            provider="mock",
            model="mock-1",
            at=FIXED_TIME,
            image_sha256=image_sha,
            prompt_version="expected",
            needs_calibration=False,
        ),
        meta=s.Meta(created_at=FIXED_TIME, updated_at=FIXED_TIME),
    )
    return json.loads(plan.to_json())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "fixtures")
    args = ap.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    img = draw_plan()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png = buf.getvalue()
    prepared = normalize_image(png, max_pixels=40_000_000, max_edge=4096)

    (out / f"{BASENAME}.png").write_bytes(png)
    raw = build_raw()
    (out / f"{BASENAME}.raw.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n")
    expected = build_expected(prepared.sha256, prepared.width, prepared.height)
    (out / f"{BASENAME}.expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1) + "\n")
    index_path = out / "mock_index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    index = {k: v for k, v in index.items() if v != f"{BASENAME}.raw.json"}
    index[prepared.sha256] = f"{BASENAME}.raw.json"
    index_path.write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    print(f"wrote {out}/{BASENAME}.{{png,raw.json,expected.json}} sha256={prepared.sha256[:12]}…")


if __name__ == "__main__":
    main()

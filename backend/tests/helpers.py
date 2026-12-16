from __future__ import annotations

import copy
import math
import random
from typing import Any

from app.plan import schema as s
from app.plan.geometry import canonical_polygon
from app.plan.postprocess import Calibration, PostprocessResult, postprocess
from app.vision.raw import RawExtraction

SHA = "0" * 64


def run(raw: dict | RawExtraction, **kw: Any) -> PostprocessResult:
    if isinstance(raw, dict):
        raw = RawExtraction.model_validate(raw)
    args = dict(
        image_width=1260,
        image_height=1200,
        image_id="sample",
        image_sha256=SHA,
        provider="mock",
        model="mock-1",
        prompt_version="test",
        plan_id="sample-2r2l",
        name="範例 兩房兩廳",
        created_at="2026-12-17T00:00:00Z",
        now="2026-12-17T00:00:00Z",
    )
    args.update(kw)
    return postprocess(raw, **args)


def codes(plan: s.PlanV1) -> list[str]:
    assert plan.extraction is not None
    return [w.code for w in plan.extraction.warnings]


def wall_set(walls: list) -> dict[tuple, tuple]:
    out = {}
    for w in walls:
        if isinstance(w, dict):
            a, b, t = (w["a"]["x"], w["a"]["y"]), (w["b"]["x"], w["b"]["y"]), w["thickness"]
        else:
            a, b, t = (w.a.x, w.a.y), (w.b.x, w.b.y), w.thickness
        out[(a, b)] = t
    return out


def rooms_by_name(rooms: list) -> dict[str, tuple]:
    out = {}
    for r in rooms:
        if isinstance(r, dict):
            name, typ, poly = r["name"], r["type"], [(p["x"], p["y"]) for p in r["polygon"]]
        else:
            name, typ, poly = r.name, r.type, [(p.x, p.y) for p in r.polygon]
        out[name] = (typ, canonical_polygon(poly))
    return out


def openings_by_key(plan: dict | s.PlanV1) -> dict[tuple, dict]:
    """Key openings by (type, label, host wall geometry) — independent of ids."""
    if not isinstance(plan, dict):
        plan = plan.model_dump(by_alias=True, exclude_none=True)
    walls = {w["id"]: ((w["a"]["x"], w["a"]["y"]), (w["b"]["x"], w["b"]["y"])) for w in plan["walls"]}
    out = {}
    for o in plan["openings"]:
        key = (o["type"], o.get("label"), walls[o["wallId"]])
        out[key] = {
            "offset": o["offset"],
            "width": o["width"],
            "height": o["height"],
            "sill": o["sill"],
            "swing": o.get("swing"),
        }
    return out


def polygons_close(p: tuple, q: tuple, tol: float) -> bool:
    return len(p) == len(q) and all(math.dist(a, b) <= tol for a, b in zip(p, q, strict=True))


def jitter(raw: dict, px: float, seed: int = 7) -> dict:
    """Seeded ±px noise on every wall/opening/label coordinate (not on dimension ticks)."""
    rng = random.Random(seed)
    raw = copy.deepcopy(raw)

    def j(p: dict) -> None:
        p["x"] += rng.uniform(-px, px)
        p["y"] += rng.uniform(-px, px)

    for w in raw["walls"]:
        j(w["a"])
        j(w["b"])
        w["thickness_px"] += rng.uniform(-0.4, 0.4)
    for o in raw["openings"]:
        j(o["a"])
        j(o["b"])
    for r in raw["rooms"]:
        j(r["label_at"])
    return raw


def shuffled(raw: dict, seed: int) -> dict:
    rng = random.Random(seed)
    raw = copy.deepcopy(raw)
    for key in ("walls", "openings", "dimensions"):
        rng.shuffle(raw[key])
    for w in raw["walls"]:
        if rng.random() < 0.5:
            w["a"], w["b"] = w["b"], w["a"]
    return raw


def calibration_for_sample() -> Calibration:
    # Top-left to top-right exterior axis corners: 9600 mm, 960 px apart.
    return Calibration(a=(150.0, 150.0), b=(1110.0, 150.0), length_mm=9600)

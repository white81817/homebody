"""Deterministic offline reconstruction provider (no network).

- photos / video: always returns the committed fixture room
  (``fixtures/reconstruction/mock_room.*`` — a 4.0 × 3.0 × 2.7 m 臥室 plus
  ``fixtures/box.glb`` of the same size), flagged with a ``DEMO_RESULT``
  warning so it can never be mistaken for a reconstruction of the user's room.
- floorplan: echoes the plan's own dimensions (overall bounding box and room
  extents) and a Blender script generated from the plan walls, so the
  cross-check passes unless the plan changes afterwards.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any

from .base import ProviderOutput, ReconstructionRequest
from .blender_script import plan_to_blender_script

DEMO_WARNING = "示範模式：此結果為固定的範例房間，並非依照您上傳的影像重建。"


def plan_extents(plan: dict[str, Any]) -> dict[str, Any] | None:
    walls = plan.get("walls") or []
    if not walls:
        return None
    xs0 = [min(w["a"]["x"], w["b"]["x"]) - w["thickness"] / 2 for w in walls]
    xs1 = [max(w["a"]["x"], w["b"]["x"]) + w["thickness"] / 2 for w in walls]
    ys0 = [min(w["a"]["y"], w["b"]["y"]) - w["thickness"] / 2 for w in walls]
    ys1 = [max(w["a"]["y"], w["b"]["y"]) + w["thickness"] / 2 for w in walls]
    default_h = (plan.get("defaults") or {}).get("wallHeight", 3000)
    height = max(w.get("height") or default_h for w in walls)
    return {"widthMm": max(xs1) - min(xs0), "depthMm": max(ys1) - min(ys0), "heightMm": height}


class MockReconstructionProvider:
    name = "mock"
    model = "mock-astra-1"

    def __init__(self, fixtures_dir: Path, *, delay_ms: int = 0):
        self.dir = fixtures_dir
        self.delay_ms = delay_ms
        self.calls = 0

    async def reconstruct(self, req: ReconstructionRequest, *, timeout_s: float) -> ProviderOutput:
        self.calls += 1
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        usage = {"input_tokens": 0, "output_tokens": 0}
        if req.mode == "floorplan":
            plan = req.plan or {}
            ceiling = (plan.get("defaults") or {}).get("ceilingHeight", 2800)
            rooms = []
            for r in plan.get("rooms") or []:
                xs = [p["x"] for p in r["polygon"]]
                ys = [p["y"] for p in r["polygon"]]
                rooms.append(
                    {
                        "name": r["name"],
                        "widthMm": max(xs) - min(xs),
                        "depthMm": max(ys) - min(ys),
                        "heightMm": r.get("ceilingHeight") or ceiling,
                        "confidence": 0.9,
                    }
                )
            geometry = {
                "rooms": rooms,
                "boundingBox": plan_extents(plan),
                "overallConfidence": 0.9,
                "estimatedErrorMm": 0,
                "scaleReference": "homebody.plan/1 JSON",
                "warnings": [DEMO_WARNING],
            }
            return ProviderOutput(
                data={"geometry": geometry, "blenderScript": plan_to_blender_script(plan)}, usage=usage
            )
        geometry = json.loads((self.dir / "reconstruction" / "mock_room.geometry.json").read_text())
        geometry["warnings"] = [DEMO_WARNING, *geometry.get("warnings", [])]
        return ProviderOutput(
            data={
                "geometry": geometry,
                "blenderScript": (self.dir / "reconstruction" / "mock_room_blender.py").read_text(),
                "glbBase64": base64.b64encode((self.dir / "box.glb").read_bytes()).decode("ascii"),
            },
            usage=usage,
        )

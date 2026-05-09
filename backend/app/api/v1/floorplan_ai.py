"""
AI floor plan recognition endpoint.
  POST /floorplan/analyze   – accept an image, call Claude vision, return parsed walls/doors/furniture
"""
from __future__ import annotations

import base64
import json
import os
import re
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.models.user import User

router = APIRouter(prefix="/floorplan", tags=["floorplan-ai"])

# ── Response schemas ───────────────────────────────────────────────────────────

class AIWall(BaseModel):
    start: Tuple[float, float]
    end: Tuple[float, float]
    thickness: float = 15.0

class AIOpening(BaseModel):
    type: str  # "door" | "window"
    wall_index: int
    position: float  # 0–1 along the wall

class AIFurniture(BaseModel):
    label: str
    position: Tuple[float, float]
    width: float
    depth: float

class AIFloorPlanResult(BaseModel):
    walls: List[AIWall] = Field(default_factory=list)
    openings: List[AIOpening] = Field(default_factory=list)
    furniture: List[AIFurniture] = Field(default_factory=list)
    scale_note: str = ""
    confidence: str = "low"

# ── Allowed MIME types ─────────────────────────────────────────────────────────

_ALLOWED = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_MAX_BYTES = 10 * 1024 * 1024  # 10 MB

_SYSTEM_PROMPT = """You are an expert floor plan interpreter.
Given a floor plan image, extract the structural elements and return ONLY valid JSON (no markdown, no explanation).

Output format:
{
  "walls": [
    {"start": [x1, y1], "end": [x2, y2], "thickness": 15}
  ],
  "openings": [
    {"type": "door"|"window", "wall_index": 0, "position": 0.5}
  ],
  "furniture": [
    {"label": "bed", "position": [x, y], "width": 200, "depth": 150}
  ],
  "scale_note": "estimated scale: 1 unit = 1 cm",
  "confidence": "high"|"medium"|"low"
}

Rules:
- All coordinates in centimeters. Assume a typical room is 300–600 cm wide.
- wall_index is the index into the walls array for openings.
- position is 0.0 (start) to 1.0 (end) along that wall.
- If you cannot determine a value, omit it or use a reasonable default.
- Return ONLY the JSON object, nothing else."""


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from a string (handles markdown code blocks)."""
    # Try direct parse first
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    # Strip markdown code block if present
    cleaned = re.sub(r"```(?:json)?\s*", "", text).strip()
    # Find first {...}
    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start >= 0 and end > start:
        return json.loads(cleaned[start:end])
    raise ValueError("No valid JSON found in response")


# ── Endpoint ───────────────────────────────────────────────────────────────────

@router.post(
    "/analyze",
    response_model=AIFloorPlanResult,
    summary="Analyze a floor plan image with Claude Vision and extract walls/doors/furniture",
)
async def analyze_floor_plan(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> AIFloorPlanResult:
    # Validate file type
    content_type = file.content_type or ""
    if content_type not in _ALLOWED:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported image type: {content_type}. Use JPEG, PNG, WebP, or GIF.",
        )

    # Read and validate size
    image_bytes = await file.read()
    if len(image_bytes) > _MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image too large. Maximum size is 10 MB.",
        )

    # Base64-encode for Anthropic API
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    # Call Claude Vision
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI recognition service is not configured (missing ANTHROPIC_API_KEY).",
        )

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            system=_SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": content_type,
                                "data": image_b64,
                            },
                        },
                        {
                            "type": "text",
                            "text": "Please analyze this floor plan and extract all walls, doors, windows, and furniture. Return the result as JSON following the specified format.",
                        },
                    ],
                }
            ],
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Claude API error: {exc}",
        ) from exc

    # Parse response
    raw_text = message.content[0].text if message.content else ""
    try:
        data = _extract_json(raw_text)
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not parse AI response as JSON: {exc}. Raw: {raw_text[:200]}",
        ) from exc

    # Build result (with safe defaults)
    walls = [
        AIWall(
            start=tuple(w["start"]),  # type: ignore[arg-type]
            end=tuple(w["end"]),  # type: ignore[arg-type]
            thickness=w.get("thickness", 15.0),
        )
        for w in data.get("walls", [])
    ]
    openings = [
        AIOpening(
            type=o.get("type", "door"),
            wall_index=int(o.get("wall_index", 0)),
            position=float(o.get("position", 0.5)),
        )
        for o in data.get("openings", [])
        if int(o.get("wall_index", 0)) < len(walls)
    ]
    furniture = [
        AIFurniture(
            label=f.get("label", "item"),
            position=tuple(f["position"]),  # type: ignore[arg-type]
            width=float(f.get("width", 100)),
            depth=float(f.get("depth", 100)),
        )
        for f in data.get("furniture", [])
    ]

    return AIFloorPlanResult(
        walls=walls,
        openings=openings,
        furniture=furniture,
        scale_note=data.get("scale_note", ""),
        confidence=data.get("confidence", "low"),
    )

"""Decode RoomPlan surface observations. Only read JSON members of USDZ, in memory."""

import math
from statistics import median
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from ..errors import ApiError
from ..plan.geometry import P, add, scale, sub
from ..security.safezip import UnsafeArchive, json_members

Scalar = Annotated[float, Field(strict=True, ge=-1000, le=1000)]
MAX_JSON = 4 * 1024 * 1024


class Surface(BaseModel):
    dimensions: tuple[Scalar, Scalar, Scalar]
    transform: Annotated[list[Scalar], Field(min_length=16, max_length=16)]
    story: int = 0

    @field_validator("transform", mode="before")
    @classmethod
    def flatten_columns(cls, v):
        if isinstance(v, list) and len(v) == 4 and all(isinstance(c, list) and len(c) == 4 for c in v):
            return [n for column in v for n in column]
        return v

    @property
    def bottom(self) -> float:
        return self.transform[13] - self.dimensions[1] / 2

    @property
    def height(self) -> int:
        return round(1000 * self.dimensions[1])

    def endpoints(self) -> tuple[P, P]:
        t = self.transform
        width, height, depth = self.dimensions
        # Local X spans the surface. The fourth column is its world centre.
        if not (0.001 <= width <= 100 and 0 < height <= 20 and 0 <= depth <= 1):
            raise ValueError("invalid dimensions")
        if not (0.99 <= math.hypot(t[0], t[2]) <= 1.01 and abs(t[5] - 1) < 0.01 and t[15] == 1):
            raise ValueError("expected an upright surface")
        centre = (1000 * t[12], 1000 * t[14])
        half = scale((t[0], t[2]), 500 * width)
        return sub(centre, half), add(centre, half)


class CapturedRoom(BaseModel):
    walls: list[Surface] = Field(min_length=1, max_length=300)
    doors: list[Surface] = Field(default_factory=list, max_length=500)
    windows: list[Surface] = Field(default_factory=list, max_length=500)
    openings: list[Surface] = Field(default_factory=list, max_length=500)

    @property
    def floor(self) -> float:
        return median(w.bottom for w in self.walls)


def read_room(data: bytes) -> CapturedRoom:
    if len(data) > MAX_JSON:
        raise ValueError("large room")
    room = CapturedRoom.model_validate_json(data)
    if any(w.height < 500 for w in room.walls):
        raise ValueError("invalid wall height")
    if len({w.story for w in room.walls + room.doors + room.windows + room.openings}) != 1:
        raise ValueError("multiple stories")
    if len(room.doors) + len(room.windows) + len(room.openings) > 500:
        raise ValueError("too many openings")
    return room


def embedded_room(data: bytes) -> CapturedRoom:
    """First valid CapturedRoom JSON member of a USDZ (ZIP), read in memory with zip-bomb,
    traversal and symlink checks (:mod:`app.security.safezip`). Nothing is extracted."""
    try:
        for blob in json_members(data, max_members=32, max_total=MAX_JSON):
            try:
                return read_room(blob)
            except ValueError:
                continue
    except UnsafeArchive:
        pass
    raise ApiError(
        422, "SCAN_UNSUPPORTED", "無法讀取 USDZ 內的房間資料，請另外匯出 RoomPlan CapturedRoom JSON。"
    )

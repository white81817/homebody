import base64
import json
from io import BytesIO
from typing import Annotated, Literal

from PIL import Image
from pydantic import Field

from ..plan.schema import Model
from ..vision.http_providers import _post

Unit = Annotated[float, Field(ge=0, le=1)]


class FurnitureDetails(Model):
    name_zh: str = Field(min_length=1, max_length=60, pattern=r"\S")
    room_group: Literal["客廳", "餐廳", "臥室", "書房", "廚房與家電", "衛浴", "玄關與收納"]
    category: str = Field(min_length=1, max_length=60)
    width_mm: int = Field(ge=150, le=5000)
    depth_mm: int = Field(ge=150, le=5000)
    height_mm: int = Field(ge=150, le=3500)
    color_hex: str = Field(default="#c8b8a6", pattern="^#[0-9a-fA-F]{6}$")
    material: Literal[
        "fabric", "leather", "wood_light", "wood_walnut", "stone", "matte_lacquer", "metal", "glass"
    ] = "fabric"


class FurnitureAnalysis(FurnitureDetails):
    found: bool
    bbox: tuple[Unit, Unit, Unit, Unit]
    notes: str = ""


class CustomFurnitureItem(FurnitureDetails):
    id: str
    created_at: str
    model_used: str
    vertex_count: int


class Photo3DPrepResponse(Model):
    prep_id: str
    analysis: FurnitureAnalysis


class GenerateRequest(FurnitureDetails):
    prep_id: str = Field(pattern="^prep_[a-f0-9]{24}$")


def analyze_furniture_mock(image_bytes, filename):
    return FurnitureAnalysis(
        found="nofurniture" not in filename.lower(),
        name_zh="單人沙發",
        category="沙發",
        room_group="客廳",
        width_mm=850,
        depth_mm=820,
        height_mm=900,
        bbox=(0, 0, 1, 1),
    )


async def analyze_furniture_openai(client, settings, image_bytes, mime_type):
    s = settings
    prompt = """辨識照片中最明顯的一件家具。請以繁體中文命名，估計毫米尺寸。
 bbox 為左、上、右、下的 0 到 1 相對座標。沒有家具時回傳 {"found":false}。
 僅回傳符合以下結構的 JSON：""" + json.dumps(
        FurnitureAnalysis.model_json_schema(by_alias=False), ensure_ascii=False
    )
    content = [
        {"type": "input_text", "text": prompt},
        {
            "type": "input_image",
            "image_url": f"data:{mime_type};base64," + base64.b64encode(image_bytes).decode(),
        },
    ]
    r = await _post(
        "openai",
        client,
        s.openai_base_url.rstrip("/") + "/v1/responses",
        headers={"Authorization": "Bearer " + s.openai_api_key.get_secret_value()},
        body={
            "model": s.astra_model or "gpt-6.3-astra",
            "store": False,
            "input": [{"role": "user", "content": content}],
            "text": {"format": {"type": "json_object"}},
        },
        timeout_s=s.extraction_timeout_s,
    )
    raw = r.get("output_text") or "".join(
        c["text"] for item in r["output"] for c in item.get("content", []) if c.get("type") == "output_text"
    )
    d = json.loads(raw)
    if d.get("found") is False:
        return analyze_furniture_mock(b"", "nofurniture")
    for key, limit in [("width_mm", 5000), ("depth_mm", 5000), ("height_mm", 3500)]:
        alias = key.split("_")[0] + "Mm"
        if alias in d:
            key = alias
        d[key] = max(150, min(limit, round(float(d[key]))))
    d["bbox"] = [max(0, min(1, float(x))) for x in d["bbox"]]
    return FurnitureAnalysis.model_validate(d)


def crop_to_bbox(image_bytes, bbox, pad=0.07, max_edge=1024):
    with Image.open(BytesIO(image_bytes)) as img:
        w, h = img.size
        left, t, r, b = bbox
        if r > left and b > t:
            img = img.crop(
                (
                    max(0, int((left - pad) * w)),
                    max(0, int((t - pad) * h)),
                    min(w, int((r + pad) * w) + 1),
                    min(h, int((b + pad) * h) + 1),
                )
            )
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        out = BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

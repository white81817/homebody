import json
import re
from typing import Literal

import httpx
from pydantic import Field

from ..errors import ApiError
from ..plan.autolayout import footprint, xy
from ..plan.geometry import signed_area
from ..plan.schema import FurnitureInstance, Model
from .audit import Floor, autofix_plan, place, widen


class Item(Model):
    catalog_id: str
    room_id: str
    color: str = Field(pattern="^#[0-9a-fA-F]{6}$")
    material: Literal[
        "fabric", "leather", "wood_light", "wood_walnut", "stone", "matte_lacquer", "metal", "glass"
    ]


class Draft(Model):
    title: str
    summary: str
    style_tag: str
    keep_existing: bool
    items: list[Item] = Field(max_length=80)


class Answer(Model):
    reply: str
    proposals: list[Draft] = Field(min_length=1, max_length=3)


def remote(body, catalog, s, refine):
    rooms = []
    for r in body.plan.rooms:
        poly = list(map(xy, r.polygon))
        xs, ys = zip(*poly, strict=True)
        rooms.append(
            dict(
                id=r.id,
                name=r.name,
                type=r.type,
                area_m2=abs(signed_area(poly)) / 1e6,
                bbox=[min(xs), min(ys), max(xs), max(ys)],
            )
        )
    groups = {}
    for i in catalog.values():
        groups.setdefault(i.room_group, []).append([i.id, i.name_zh, i.width_mm, i.depth_mm])
    data = dict(
        message=body.message,
        history=[h.model_dump() for h in body.history[-12:]],
        rooms=rooms,
        openings=[o.model_dump(exclude_none=True) for o in body.plan.openings],
        furniture=[f.model_dump(exclude_none=True) for f in body.plan.furniture or []],
        catalog=groups,
    )
    instruction = (
        "你是台灣住宅空間設計師。以親切精簡的繁體中文回覆，"
        "僅用提供的房間 id 與家具 catalogId，搭配合適的材質與色碼。"
        + (
            "微調現況，保留原家具，給一至兩案。同房同款代表更新配色。"
            if refine
            else "給兩至三種不同配置方案。"
        )
        + "僅回傳符合以下結構的 JSON："
        + json.dumps(Answer.model_json_schema(), ensure_ascii=False)
    )
    try:
        if not s.openai_api_key:
            raise ValueError
        res = httpx.post(
            s.openai_base_url.rstrip("/") + "/v1/responses",
            headers={"Authorization": "Bearer " + s.openai_api_key.get_secret_value()},
            timeout=s.extraction_timeout_s,
            json=dict(
                model=s.astra_model or "gpt-6.3-astra",
                store=False,
                input=[
                    dict(role="system", content=instruction),
                    dict(role="user", content=json.dumps(data, ensure_ascii=False)),
                ],
                text=dict(format=dict(type="json_object")),
            ),
        )
        res.raise_for_status()
        payload = res.json()
        raw = payload.get("output_text") or "".join(
            c["text"]
            for item in payload.get("output", [])
            for c in item.get("content", [])
            if c.get("type") == "output_text"
        )
        answer = Answer.model_validate_json(raw)
        if not refine and len(answer.proposals) < 2:
            raise ValueError
        return answer
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise ApiError(502, "PLANNER_FAILED", "暫時無法產生規劃方案，請稍後再試。") from None


def targets(body):
    labels = {
        "客廳": "living",
        "主臥": "master_bedroom",
        "次臥": "bedroom",
        "玄關": "entrance",
        "餐廳": "dining",
    }
    requested = {v for k, v in labels.items() if k in body.message}
    return {r.id for r in body.plan.rooms if r.type in requested or r.name in body.message} or {
        r.id for r in body.plan.rooms
    }


def mock(body, catalog, refine):
    text = " ".join([h.content for h in body.history[-8:] if h.role == "user"] + [body.message])
    family = bool(re.search("親子|兩大一小|小孩", text))
    storage = "收納" in text
    study = "書房" in text
    palettes = {
        "暖沙原木": ("#E2CBAD", "#C39E76"),
        "奶油北歐": ("#F4EADC", "#D7BA93"),
        "現代簡約": ("#A8B0B4", "#85634C"),
    }
    styles = re.findall("暖沙|原木|奶油|北歐|現代", text)
    first = next((p for p in palettes if styles and styles[-1] in p), "暖沙原木")
    drafts = []
    floor = Floor(body.plan)
    for n in range(1 if refine else 2):
        style = first if not n else next(p for p in palettes if p != first)

        def choice(key, r, style=style):
            soft = getattr(catalog[key].model, "primitive", None) in (
                "bed",
                "sofa",
                "sectional",
                "chair",
                "office",
            )
            return Item(
                catalog_id=key,
                room_id=r,
                color=palettes[style][0 if soft else 1],
                material="fabric" if soft else ("wood_walnut" if style == "現代簡約" else "wood_light"),
            )

        items = []
        if refine and re.search("色|暖沙|原木|奶油|北歐|現代", body.message):
            for f in body.plan.furniture or []:
                room = floor.room(footprint(f))
                if room in targets(body) and f.catalog_id in catalog:
                    items.append(choice(f.catalog_id, room))
        for r in body.plan.rooms:
            if refine and r.id not in targets(body):
                continue
            study_ids = ["desk-140" if n else "desk", "office-chair", "bookcase"]
            ids = {
                "living": ["sofa-2" if n else "sofa-3", "tv-low" if n else "tv-console"],
                "entrance": ["shoe-wide" if family or storage else "shoe-cabinet"],
                "master_bedroom": [
                    "bed-double" if n else "bed-queen",
                    "wardrobe-3" if storage else "wardrobe",
                ],
                "bedroom": study_ids if study else ["bed-single", "desk" if family else "wardrobe"],
                "study": study_ids,
                "dining": ["dining-4" if family or not n else "dining-2", "dining-chair", "dining-chair"],
                "kitchen": ["kitchen-counter", "fridge"],
                "storage": ["storage-shelf"],
            }.get(r.type, ["storage" if n else "bookcase"] if r.type == "other" else [])
            if r.type == "living":
                if family and not any(x.type == "entrance" for x in body.plan.rooms):
                    ids.append("shoe-wide")
                if n or storage:
                    ids.append("storage")
                elif not family and "走道" not in text:
                    ids.append("coffee-round")
            if "梳妝" in text and r.type in ("master_bedroom", "bedroom"):
                ids.insert(1, "vanity-desk")
            if refine and body.plan.furniture:
                ids = [
                    key
                    for key in ids
                    if any(
                        word in body.message and key.startswith(prefix)
                        for word, prefix in [
                            ("沙發", "sofa"),
                            ("電視", "tv"),
                            ("餐桌", "dining-"),
                            ("梳妝", "vanity"),
                            ("鞋櫃", "shoe"),
                            ("收納", "storage"),
                            ("書房", "desk"),
                        ]
                    )
                ]
            items.extend(choice(key, r.id) for key in ids if key in catalog)
        title = (
            "局部微調"
            if refine
            else ("彈性收納" if n else "親子活動空間" if family else "機能收納" if storage else "自在動線")
        )
        drafts.append(
            Draft(
                title=f"方案 {'AB'[n]}：{title}",
                summary="優先安排收納，讓日常用品隨手可取。"
                if n or storage
                else "保留主要通道，讓家人進出和活動更自在。",
                style_tag=style,
                keep_existing=refine,
                items=items[:80],
            )
        )
    return Answer(
        reply="我保留了原有家具，您可以預覽調整後的空間。"
        if refine
        else "我整理了兩種配置，先看看哪一種更貼近您的生活習慣。",
        proposals=drafts,
    )


def chat(body, catalog, s):
    if not body.plan.rooms:
        raise ApiError(422, "PLAN_EMPTY", "請先完成房間輪廓。")
    refine = body.mode == "refine" or (
        body.mode == "auto" and bool(body.history) and not re.search("方案|重新規劃|提案", body.message)
    )
    offline = s.planner_provider == "mock" or (
        s.planner_provider == "auto" and (s.vision_provider == "mock" or not s.openai_api_key)
    )
    answer = mock(body, catalog, refine) if offline else remote(body, catalog, s, refine)
    floor = Floor(body.plan)
    proposals = []
    for n, draft in enumerate(answer.proposals[: 2 if refine else 3]):
        plan = body.plan.model_copy(deep=True)
        plan.furniture = (plan.furniture or []) if refine or draft.keep_existing else []
        used = {
            x.id
            for group in (plan.walls, plan.rooms, plan.columns, plan.openings, plan.furniture)
            for x in group
        }
        skipped = 0
        existing = plan.furniture.copy()
        for index, item in enumerate(draft.items):
            key = item.catalog_id
            r = item.room_id
            if key not in catalog or r not in floor.polys:
                skipped += 1
                continue
            matches = [f for f in existing if f.catalog_id == key and floor.room(footprint(f)) == r]
            if matches:
                for f in matches:
                    f.color, f.material = item.color, item.material
                continue
            c = catalog[key]
            uid = f"planner-{n}-{index}"
            while uid in used:
                uid += "x"
            used.add(uid)
            f = FurnitureInstance(
                id=uid,
                catalog_id=key,
                size=dict(w=c.width_mm, d=c.depth_mm, h=c.height_mm),
                at=dict(x=0, y=0),
                rotation=n * 90,
                color=item.color,
                material=item.material,
                elevation=c.lift_mm,
            )
            placed = place(floor, r, f, plan.furniture, catalog, n, wide="走道" in body.message)
            if placed and len(plan.furniture) < 1000:
                plan.furniture.append(placed)
            else:
                skipped += 1
        if refine and re.search("走道|通道|動線|寬敞", body.message):
            widen(plan, floor, catalog, targets(body))
        plan, _, audit = autofix_plan(plan, catalog)
        if audit.critical_count or not plan.furniture:
            continue
        summary = draft.summary + (f" 另有 {skipped} 件家具無法安全放入，已略過。" if skipped else "")
        proposals.append(
            dict(
                id=f"proposal-{n}",
                title=draft.title,
                styleTag=draft.style_tag,
                summary=summary,
                plan=plan,
                auditSummary=dict(score=audit.score, criticalCount=0, issueCount=audit.issue_count),
            )
        )
    if len(proposals) < (1 if refine else 2):
        raise ApiError(422, "NO_SPACE", "可用空間不足，請確認房間比例與家具尺寸。")
    return dict(reply=answer.reply, proposals=proposals)

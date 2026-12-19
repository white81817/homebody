"""Deterministic observation matching against active catalogue snapshots."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from math import isfinite
from unicodedata import normalize

from pydantic import TypeAdapter

from ..catalog import SEED, Catalog, CatalogItem
from . import schema as s
from .geometry import point_in_polygon, signed_area

CatalogSource = Sequence[CatalogItem] | Catalog | None


@dataclass(frozen=True)
class FurnitureObservation:
    kind: str
    x_mm: float
    y_mm: float
    label: str | None = None
    width_mm: float | None = None
    depth_mm: float | None = None
    rotation_deg: float = 0
    confidence: float = 0.7


# Keys are catalogue primitives. Keep distinct uses of the same category separate.
_NAMES = {
    "sofa": "沙發 雙人沙發 三人沙發 couch",
    "sectional": "l_sofa l_shaped_sofa l型沙發 l形沙發",
    "armchair": "單人沙發 扶手椅 lounge",
    "coffee": "coffee_table 茶几",
    "tv": "tv_console tv_stand 電視櫃",
    "table": "dining_table 餐桌",
    "chair": "dining_chair 餐椅 椅子",
    "bed": "bed_double double_bed queen_bed king_bed bed_single single_bed 床 雙人床 單人床 加大雙人床",
    "drawers": "nightstand 床頭櫃",
    "wardrobe": "closet 衣櫃",
    "desk": "書桌 辦公桌",
    "office": "office_chair 辦公椅",
    "shelf": "bookshelf bookcase 書櫃 書架",
    "cabinet": "收納櫃 櫃子",
    "pantry": "sideboard 餐邊櫃",
    "shoe": "shoe_cabinet 鞋櫃",
    "fridge": "refrigerator 冰箱",
    "counter": "kitchen_counter stove sink_kitchen 流理台 瓦斯爐",
    "island": "kitchen_island 中島",
    "toilet": "馬桶",
    "basin": "bathroom_sink vanity 洗手台 洗手臺",
    "shower": "淋浴間",
    "bathtub": "浴缸",
    "washer": "washing_machine 洗衣機",
    "lamp": "floor_lamp 立燈",
    "stool": "凳子 吧台椅",
    "rug": "地毯",
    "tv_screen": "wall_tv television 壁掛電視 電視機",
    "bench": "長凳 腳凳",
    "beanbag": "懶骨頭",
    "plant": "盆栽 植栽",
    "pendant": "pendant_light 吊燈",
    "bunk": "bunk_bed 上下舖",
    "crib": "嬰兒床",
    "dresser": "六斗櫃",
    "mirror": "全身鏡",
    "piano": "電鋼琴 鋼琴",
    "sink_cabinet": "浴櫃",
    "towel_rack": "毛巾架",
    "cat_tree": "貓跳台",
    "pet_bed": "寵物窩",
}
_ALIASES = {name: key for key, names in _NAMES.items() for name in [key, *names.split()]}
_BED_WIDTH = {
    "bed_single": 970,
    "single_bed": 970,
    "單人床": 970,
    "queen_bed": 1880,
    "king_bed": 1820,
    "加大雙人床": 1880,
}


def _key(value: str | None) -> str:
    return "_".join(normalize("NFKC", value or "").lower().replace("-", " ").split())


@cache
def _seed() -> tuple[CatalogItem, ...]:
    return TypeAdapter(tuple[CatalogItem, ...]).validate_json(SEED.read_bytes())


def _items(catalog: CatalogSource) -> Sequence[CatalogItem]:
    if isinstance(catalog, Catalog):
        return catalog.search(
            style=None, category=None, q=None, min_price=None, max_price=None, limit=-1, offset=0
        )[0]
    return _seed() if catalog is None else catalog


def _primitive(item: CatalogItem) -> str | None:
    primitive = getattr(item.model, "primitive", None)
    if primitive not in (None, "box"):
        return primitive
    return _ALIASES.get(_key(item.category))


def _sane(value: float | None) -> bool:
    return value is not None and 1 <= value <= 20000


_SPECIFIC = {
    "king_bed": "bed-king",
    "特大雙人床": "bed-king",
    "four_seater_sofa": "sofa-4",
    "四人沙發": "sofa-4",
    "curved_sofa": "sofa-arc",
    "left_chaise": "sofa-left",
    "right_chaise": "sofa-l",
    "round_dining_table": "dining-round",
    "dishwasher": "dishwasher",
    "air_conditioner": "ac-wall",
    "top_load_washer": "washer-top",
    "左貴妃": "sofa-left",
    "右貴妃": "sofa-l",
    "左貴妃椅沙發": "sofa-left",
    "右貴妃椅沙發": "sofa-l",
    "laundry_sink": "laundry-sink",
    "長凳": "dining-bench",
    "ottoman": "ottoman",
    "floor_mirror": "full-mirror",
    "wall_mirror": "entry-mirror",
    "圓形餐桌": "dining-round",
    "雙盆浴櫃": "basin-double",
}


@cache
def _expanded_ids() -> frozenset[str]:
    return frozenset(i.id for i in _seed() if int(i.slug.split("-")[0]) > 30)


@cache
def _specific_ids() -> dict[str, str]:
    # Exact catalogue labels are stronger evidence than approximate dimensions.
    return {_key(i.name_zh): i.id for i in _seed() if i.id in _expanded_ids()} | _SPECIFIC


def match_catalog_item(obs: FurnitureObservation, catalog: CatalogSource = None) -> CatalogItem | None:
    name = _key(obs.kind)
    label = _key(obs.label)
    items = _items(catalog)
    for key in (label, name):
        if target_id := _specific_ids().get(key):
            match = next((i for i in items if i.id == target_id), None)
            if match:
                return match

    if name not in _ALIASES or (
        (name == "bed" and (label in _BED_WIDTH or _ALIASES.get(label) in {"crib", "bunk"}))
        or (name == "sofa" and _ALIASES.get(label) in {"sectional", "armchair", "beanbag"})
    ):
        name = label
    primitive = _ALIASES.get(name)
    if not primitive:
        return None
    width, depth = obs.width_mm, obs.depth_mm
    # Unmeasured decor was historically ignored by the extraction pipeline.
    measured = _sane(width) or _sane(depth)
    if primitive in {"rug", "lamp"} and not measured:
        return None
    if primitive == "bed" and not _sane(width):
        width = _BED_WIDTH.get(name, 1580)

    def score(item: CatalogItem):
        error = sum(
            (actual - target) ** 2
            for actual, target in ((item.width_mm, width), (item.depth_mm, depth))
            if target is not None and _sane(target)
        )
        return error, item.id in _expanded_ids(), item.slug, item.id

    def candidate(item: CatalogItem) -> bool:
        if _primitive(item) != primitive:
            return False
        # Keep the original choices for generic observations. A close measurement
        # can opt into a new variant, even when the original has been retired.
        if item.id not in _expanded_ids() or primitive not in _original_primitives():
            return True
        tolerance = 0.05 if _sane(obs.width_mm) and _sane(obs.depth_mm) else 0.02
        return measured and all(
            abs(actual - target) <= actual * tolerance
            for actual, target in ((item.width_mm, obs.width_mm), (item.depth_mm, obs.depth_mm))
            if target is not None and _sane(target)
        )

    return min(filter(candidate, items), key=score, default=None)


@cache
def _original_primitives() -> frozenset[str | None]:
    return frozenset(_primitive(i) for i in _seed() if i.id not in _expanded_ids())


def _length(value: float | None, default: int) -> int:
    if value is not None and _sane(value) and default * 0.5 <= value <= default * 1.8:
        return round(value)
    return default


def place_observed_furniture(
    observations: Iterable[FurnitureObservation],
    catalog: CatalogSource = None,
    *,
    existing_ids: Iterable[str] = (),
) -> list[s.FurnitureInstance]:
    used = set(existing_ids)
    items = _items(catalog)
    placed = []
    n = 1
    for obs in observations:
        item = match_catalog_item(obs, items)
        if not item or not all(abs(v) <= s.MAX_COORD for v in (obs.x_mm, obs.y_mm)):
            continue
        while f"f{n}" in used:
            n += 1
        angle = obs.rotation_deg if isfinite(obs.rotation_deg) else 0
        placed.append(
            s.FurnitureInstance(
                id=f"f{n}",
                catalog_id=item.id,
                at=s.Pt(x=round(obs.x_mm), y=round(obs.y_mm)),
                rotation=angle if abs(angle) <= 360 else angle % 360,
                size=s.FurnitureSize(
                    w=_length(obs.width_mm, item.width_mm),
                    d=_length(obs.depth_mm, item.depth_mm),
                    h=item.height_mm,
                ),
                elevation=item.lift_mm,
                label=obs.label[:120] if obs.label else None,
            )
        )
        n += 1
    return placed


_RULES: list[tuple[set[str], str, s.RoomType]] = [
    ({"toilet", "basin", "shower", "bathtub", "towel_rack", "sink_cabinet"}, "衛浴", "bathroom"),
    ({"counter", "fridge", "island"}, "廚房", "kitchen"),
    ({"bed", "bunk", "crib"}, "臥室", "bedroom"),
    ({"sofa", "sectional", "tv", "coffee", "tv_screen"}, "客廳", "living"),
    ({"table"}, "餐廳", "dining"),
    ({"desk", "piano"}, "書房", "study"),
    ({"washer"}, "工作陽台", "balcony"),
    ({"shoe"}, "玄關", "entrance"),
]


def infer_rooms(
    rooms: list[s.Room], furniture: list[s.FurnitureInstance], warnings: list[s.PlanWarning]
) -> None:
    primitives = {i.id: _primitive(i) for i in _seed()}
    primitives.update({"laundry-sink": "washer", "entry-console": "shoe", "dishwasher": "counter"})
    inferred = set()
    bedrooms = []
    for room in rooms:
        if room.name != "未命名空間":
            continue
        polygon = [(p.x, p.y) for p in room.polygon]
        kinds = {
            primitives.get(f.catalog_id) for f in furniture if point_in_polygon((f.at.x, f.at.y), polygon)
        }
        for triggers, name, room_type in _RULES:
            if triggers.intersection(kinds):
                room.name, room.type = name, room_type
                inferred.add(room.id)
                if room_type == "bedroom":
                    bedrooms.append((abs(signed_area(polygon)), room))
                break
    if bedrooms and not any(r.type == "master_bedroom" for r in rooms):
        max(bedrooms, key=lambda pair: pair[0])[1].name = "主臥室"
    warnings[:] = [w for w in warnings if w.code != "UNLABELED_ROOM" or not inferred.intersection(w.refs)]

"""zh-TW room label → room type."""

from __future__ import annotations

# Order matters: more specific keys first.
_RULES: list[tuple[tuple[str, ...], str]] = [
    (("主臥", "主人房", "主卧"), "master_bedroom"),
    (("工作陽台", "工作陽臺", "洗衣", "後陽台"), "utility"),
    (("陽台", "陽臺", "露台", "露臺", "花台"), "balcony"),
    (("客廳", "起居"), "living"),
    (("餐廳", "餐"), "dining"),
    (("廚房", "廚", "厨"), "kitchen"),
    (("衛浴", "浴室", "廁所", "化妝室", "衛生間", "盥洗", "浴", "衛", "廁"), "bathroom"),
    (("玄關", "門廳", "入口"), "entrance"),
    (("書房", "和室", "工作室", "書"), "study"),
    (("儲藏", "儲物", "收納", "儲", "更衣"), "storage"),
    (("走道", "走廊", "過道", "廊"), "corridor"),
    (("臥", "卧", "房", "孝親"), "bedroom"),
]


def room_type_for(name: str) -> str:
    for keys, room_type in _RULES:
        if any(k in name for k in keys):
            return room_type
    return "other"

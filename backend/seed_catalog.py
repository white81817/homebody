"""
Seed script: populate furniture_items and materials tables with sample data.
Run inside Docker:
  docker compose exec backend python seed_catalog.py
"""
import asyncio
import uuid
from app.core.database import AsyncSessionLocal
from app.models.catalog import FurnitureItem, FurnitureCategory, Material, MaterialCategory


FURNITURE = [
    # ── Sofas ──────────────────────────────────────────────────────────────────
    dict(name="雙人沙發", category=FurnitureCategory.sofa, width_cm=180, depth_cm=85, height_cm=80,
         description="現代風格雙人布藝沙發", tags=["沙發", "客廳", "布藝"]),
    dict(name="三人沙發", category=FurnitureCategory.sofa, width_cm=220, depth_cm=90, height_cm=80,
         description="北歐風格三人沙發", tags=["沙發", "客廳"]),
    dict(name="L形沙發", category=FurnitureCategory.sofa, width_cm=280, depth_cm=160, height_cm=80,
         description="L形轉角沙發，附貴妃椅", tags=["沙發", "轉角", "客廳"]),
    dict(name="單人沙發椅", category=FurnitureCategory.sofa, width_cm=80, depth_cm=80, height_cm=85,
         description="舒適單人沙發椅", tags=["沙發", "單人"]),
    dict(name="懶人沙發", category=FurnitureCategory.sofa, width_cm=110, depth_cm=100, height_cm=70,
         description="豆袋懶人沙發", tags=["沙發", "懶人"]),

    # ── Chairs ─────────────────────────────────────────────────────────────────
    dict(name="餐椅", category=FurnitureCategory.chair, width_cm=45, depth_cm=50, height_cm=85,
         description="簡約實木餐椅", tags=["椅子", "餐廳"]),
    dict(name="辦公椅", category=FurnitureCategory.chair, width_cm=65, depth_cm=65, height_cm=110,
         description="人體工學辦公椅", tags=["椅子", "辦公"]),
    dict(name="吧台椅", category=FurnitureCategory.chair, width_cm=40, depth_cm=40, height_cm=75,
         description="高腳吧台椅", tags=["椅子", "吧台"]),
    dict(name="休閒椅", category=FurnitureCategory.chair, width_cm=70, depth_cm=75, height_cm=80,
         description="北歐風休閒椅", tags=["椅子", "休閒"]),
    dict(name="搖椅", category=FurnitureCategory.chair, width_cm=75, depth_cm=100, height_cm=100,
         description="木製搖椅", tags=["椅子", "搖椅"]),

    # ── Tables ─────────────────────────────────────────────────────────────────
    dict(name="四人餐桌", category=FurnitureCategory.table, width_cm=120, depth_cm=75, height_cm=75,
         description="實木四人餐桌", tags=["桌子", "餐廳"]),
    dict(name="六人餐桌", category=FurnitureCategory.table, width_cm=180, depth_cm=90, height_cm=75,
         description="六人長形餐桌", tags=["桌子", "餐廳"]),
    dict(name="茶几", category=FurnitureCategory.table, width_cm=100, depth_cm=60, height_cm=45,
         description="客廳茶几", tags=["桌子", "客廳", "茶几"]),
    dict(name="書桌", category=FurnitureCategory.table, width_cm=120, depth_cm=60, height_cm=75,
         description="簡約書桌", tags=["桌子", "書房"]),
    dict(name="床頭桌", category=FurnitureCategory.table, width_cm=50, depth_cm=40, height_cm=55,
         description="床頭小圓桌", tags=["桌子", "臥室", "床頭"]),
    dict(name="梳妝台", category=FurnitureCategory.table, width_cm=100, depth_cm=50, height_cm=75,
         description="附鏡梳妝台", tags=["桌子", "臥室", "梳妝"]),

    # ── Beds ───────────────────────────────────────────────────────────────────
    dict(name="雙人床 (Queen)", category=FurnitureCategory.bed, width_cm=153, depth_cm=203, height_cm=45,
         description="標準Queen Size雙人床", tags=["床", "臥室"]),
    dict(name="雙人床 (King)", category=FurnitureCategory.bed, width_cm=183, depth_cm=203, height_cm=45,
         description="King Size雙人大床", tags=["床", "臥室"]),
    dict(name="單人床", category=FurnitureCategory.bed, width_cm=90, depth_cm=200, height_cm=40,
         description="單人床", tags=["床", "臥室"]),
    dict(name="上下舖", category=FurnitureCategory.bed, width_cm=100, depth_cm=200, height_cm=160,
         description="雙層上下舖", tags=["床", "兒童"]),

    # ── Storage ────────────────────────────────────────────────────────────────
    dict(name="衣櫃 (雙門)", category=FurnitureCategory.storage, width_cm=120, depth_cm=60, height_cm=200,
         description="雙門衣櫃", tags=["收納", "臥室", "衣櫃"]),
    dict(name="衣櫃 (三門)", category=FurnitureCategory.storage, width_cm=180, depth_cm=60, height_cm=200,
         description="三門大衣櫃", tags=["收納", "臥室", "衣櫃"]),
    dict(name="書櫃", category=FurnitureCategory.storage, width_cm=90, depth_cm=35, height_cm=180,
         description="五層書櫃", tags=["收納", "書房"]),
    dict(name="電視櫃", category=FurnitureCategory.storage, width_cm=160, depth_cm=45, height_cm=50,
         description="低矮電視矮櫃", tags=["收納", "客廳"]),
    dict(name="玄關鞋櫃", category=FurnitureCategory.storage, width_cm=100, depth_cm=35, height_cm=80,
         description="玄關翻蓋鞋櫃", tags=["收納", "玄關"]),
    dict(name="廚房島台", category=FurnitureCategory.storage, width_cm=120, depth_cm=60, height_cm=90,
         description="廚房中島台", tags=["收納", "廚房"]),

    # ── Lighting ───────────────────────────────────────────────────────────────
    dict(name="落地燈", category=FurnitureCategory.lighting, width_cm=40, depth_cm=40, height_cm=160,
         description="北歐風落地燈", tags=["燈具", "客廳"]),
    dict(name="台燈", category=FurnitureCategory.lighting, width_cm=30, depth_cm=30, height_cm=50,
         description="書桌台燈", tags=["燈具", "桌燈"]),
    dict(name="吊燈", category=FurnitureCategory.lighting, width_cm=50, depth_cm=50, height_cm=30,
         description="餐廳吊燈", tags=["燈具", "餐廳", "吊燈"]),

    # ── Decoration ─────────────────────────────────────────────────────────────
    dict(name="植物盆栽 (大)", category=FurnitureCategory.decoration, width_cm=40, depth_cm=40, height_cm=100,
         description="室內觀葉植物", tags=["裝飾", "植物"]),
    dict(name="植物盆栽 (小)", category=FurnitureCategory.decoration, width_cm=20, depth_cm=20, height_cm=40,
         description="小型桌上植物", tags=["裝飾", "植物"]),
    dict(name="地毯 (小)", category=FurnitureCategory.decoration, width_cm=120, depth_cm=180, height_cm=2,
         description="客廳地毯", tags=["裝飾", "地毯"]),
    dict(name="地毯 (大)", category=FurnitureCategory.decoration, width_cm=200, depth_cm=300, height_cm=2,
         description="大尺寸地毯", tags=["裝飾", "地毯"]),
]


MATERIALS = [
    # ── Wood ───────────────────────────────────────────────────────────────────
    dict(name="橡木木紋", category=MaterialCategory.wood, tiling_u=2.0, tiling_v=2.0),
    dict(name="深色胡桃木", category=MaterialCategory.wood, tiling_u=2.0, tiling_v=2.0),
    dict(name="白蠟木淺色", category=MaterialCategory.wood, tiling_u=2.0, tiling_v=2.0),
    dict(name="竹地板", category=MaterialCategory.wood, tiling_u=3.0, tiling_v=1.0),
    dict(name="松木原色", category=MaterialCategory.wood, tiling_u=2.0, tiling_v=2.0),

    # ── Tile ───────────────────────────────────────────────────────────────────
    dict(name="白色方形磁磚", category=MaterialCategory.tile, tiling_u=4.0, tiling_v=4.0),
    dict(name="大理石磁磚", category=MaterialCategory.tile, tiling_u=2.0, tiling_v=2.0),
    dict(name="地鐵磚 (白)", category=MaterialCategory.tile, tiling_u=6.0, tiling_v=3.0),
    dict(name="六角磁磚", category=MaterialCategory.tile, tiling_u=4.0, tiling_v=4.0),
    dict(name="木紋磁磚", category=MaterialCategory.tile, tiling_u=2.0, tiling_v=4.0),
    dict(name="灰色石板", category=MaterialCategory.tile, tiling_u=2.0, tiling_v=2.0),

    # ── Paint ──────────────────────────────────────────────────────────────────
    dict(name="純白乳膠漆", category=MaterialCategory.paint, tiling_u=1.0, tiling_v=1.0),
    dict(name="淺灰塗料", category=MaterialCategory.paint, tiling_u=1.0, tiling_v=1.0),
    dict(name="奶油白", category=MaterialCategory.paint, tiling_u=1.0, tiling_v=1.0),
    dict(name="莫蘭迪綠", category=MaterialCategory.paint, tiling_u=1.0, tiling_v=1.0),
    dict(name="深藍塗料", category=MaterialCategory.paint, tiling_u=1.0, tiling_v=1.0),

    # ── Concrete ───────────────────────────────────────────────────────────────
    dict(name="清水模混凝土", category=MaterialCategory.concrete, tiling_u=2.0, tiling_v=2.0),
    dict(name="水泥砂漿", category=MaterialCategory.concrete, tiling_u=3.0, tiling_v=3.0),
    dict(name="拋光混凝土", category=MaterialCategory.concrete, tiling_u=2.0, tiling_v=2.0),

    # ── Carpet ─────────────────────────────────────────────────────────────────
    dict(name="短毛地毯 (米白)", category=MaterialCategory.carpet, tiling_u=2.0, tiling_v=2.0),
    dict(name="長毛地毯 (灰)", category=MaterialCategory.carpet, tiling_u=1.5, tiling_v=1.5),
    dict(name="波斯地毯", category=MaterialCategory.carpet, tiling_u=1.0, tiling_v=1.0),

    # ── Metal ──────────────────────────────────────────────────────────────────
    dict(name="不鏽鋼拉絲", category=MaterialCategory.metal, tiling_u=3.0, tiling_v=3.0),
    dict(name="黑色鐵件", category=MaterialCategory.metal, tiling_u=2.0, tiling_v=2.0),
    dict(name="黃銅", category=MaterialCategory.metal, tiling_u=2.0, tiling_v=2.0),

    # ── Glass ──────────────────────────────────────────────────────────────────
    dict(name="清玻璃", category=MaterialCategory.glass, tiling_u=1.0, tiling_v=1.0),
    dict(name="磨砂玻璃", category=MaterialCategory.glass, tiling_u=1.0, tiling_v=1.0),
    dict(name="茶色玻璃", category=MaterialCategory.glass, tiling_u=1.0, tiling_v=1.0),
]


async def seed() -> None:
    async with AsyncSessionLocal() as session:
        # Check if already seeded
        from sqlalchemy import select, func
        count = (await session.execute(select(func.count()).select_from(FurnitureItem))).scalar_one()
        if count > 0:
            print(f"Already seeded: {count} furniture items. Skipping.")
        else:
            for data in FURNITURE:
                session.add(FurnitureItem(id=uuid.uuid4(), is_active=True, **data))
            await session.flush()
            print(f"Inserted {len(FURNITURE)} furniture items.")

        mat_count = (await session.execute(select(func.count()).select_from(Material))).scalar_one()
        if mat_count > 0:
            print(f"Already seeded: {mat_count} materials. Skipping.")
        else:
            for data in MATERIALS:
                session.add(Material(id=uuid.uuid4(), is_active=True, **data))
            await session.flush()
            print(f"Inserted {len(MATERIALS)} materials.")

        await session.commit()
        print("Done.")


if __name__ == "__main__":
    asyncio.run(seed())

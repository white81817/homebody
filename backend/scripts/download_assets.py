"""
CC0 Asset Downloader – fetches GLB models from Poly Pizza and PBR materials from Ambient CG,
uploads them to MinIO, and updates the catalog database.

Usage (run inside the backend Docker container):
  docker compose exec backend python scripts/download_assets.py

Required environment variables:
  POLY_PIZZA_API_KEY  – free key from https://poly.pizza/developers (optional; skips 3D models if absent)
  DATABASE_URL        – already set in docker-compose
  S3_ENDPOINT_URL     – already set in docker-compose
  S3_ACCESS_KEY       – already set in docker-compose
  S3_SECRET_KEY       – already set in docker-compose
  S3_BUCKET           – already set in docker-compose
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

# ── Add project root to path so app imports work ─────────────────────────────
sys.path.insert(0, str(Path(__file__).parent.parent))

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────

POLY_PIZZA_API_KEY = os.environ.get("POLY_PIZZA_API_KEY", "")
POLY_PIZZA_BASE = "https://api.poly.pizza/v1"

AMBIENT_CG_BASE = "https://ambientcg.com/api/v2/full_json"

# How many assets to download per category
MAX_PER_CATEGORY = 20

# Ambient CG material categories we care about → DB MaterialCategory
AMBIENTCG_QUERIES: List[Dict[str, Any]] = [
    {"q": "Wood",     "db_category": "wood"},
    {"q": "Tiles",    "db_category": "tile"},
    {"q": "Paint",    "db_category": "paint"},
    {"q": "Concrete", "db_category": "concrete"},
    {"q": "Carpet",   "db_category": "carpet"},
    {"q": "Metal",    "db_category": "metal"},
    {"q": "Glass",    "db_category": "glass"},
]

# Poly Pizza search terms → DB FurnitureCategory
POLY_PIZZA_QUERIES: List[Dict[str, Any]] = [
    {"q": "sofa",      "db_category": "sofa"},
    {"q": "chair",     "db_category": "chair"},
    {"q": "table",     "db_category": "table"},
    {"q": "bed",       "db_category": "bed"},
    {"q": "shelf",     "db_category": "storage"},
    {"q": "lamp",      "db_category": "lighting"},
    {"q": "plant",     "db_category": "decoration"},
]


# ── HTTP helpers ──────────────────────────────────────────────────────────────

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://ambientcg.com/",
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
}


def fetch_json(url: str, headers: Optional[Dict[str, str]] = None) -> Any:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def fetch_bytes(url: str, headers: Optional[Dict[str, str]] = None) -> bytes:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


# ── MinIO / S3 upload (via boto3) ─────────────────────────────────────────────

def get_s3_client():
    try:
        import boto3
    except ImportError:
        log.error("boto3 is not installed. Run: pip install boto3")
        raise

    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    )


def upload_to_s3(s3, bucket: str, key: str, data: bytes, content_type: str) -> str:
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=data,
        ContentType=content_type,
    )
    # Use S3_PUBLIC_URL if set (browser-accessible URL), otherwise fall back to S3_ENDPOINT_URL
    endpoint = os.environ.get("S3_PUBLIC_URL", "").rstrip("/")
    if not endpoint:
        endpoint = os.environ["S3_ENDPOINT_URL"].rstrip("/")
        # Strip the bucket from endpoint if it's already in public URL
        return f"{endpoint}/{bucket}/{key}"
    return f"{endpoint}/{key}"


# ── Ambient CG material downloader ───────────────────────────────────────────

def download_ambientcg_materials(s3, bucket: str, db_session) -> int:
    from app.models.catalog import Material, MaterialCategory

    count = 0
    for entry in AMBIENTCG_QUERIES:
        q = entry["q"]
        db_cat = entry["db_category"]
        log.info(f"[AmbientCG] Querying: {q} → {db_cat}")

        try:
            url = (
                f"{AMBIENT_CG_BASE}"
                f"?method=getListOfAssets&type=Material&q={q}&sort=Popular"
                f"&limit={MAX_PER_CATEGORY}&include=downloadData"
            )
            data = fetch_json(url)
        except Exception as exc:
            log.warning(f"  Failed to query AmbientCG for '{q}': {exc}")
            continue

        assets = data.get("foundAssets", [])
        log.info(f"  Found {len(assets)} assets")

        for asset in assets[:MAX_PER_CATEGORY]:
            asset_id = asset.get("assetId", "")
            name_en = asset.get("displayName", asset_id)

            # Use preview image (512-PNG or best available) as albedo swatch
            preview_imgs = asset.get("previewImage", {})
            preview_url = (
                preview_imgs.get("512-PNG")
                or preview_imgs.get("256-PNG")
                or preview_imgs.get("1024-PNG")
                or preview_imgs.get("128-PNG")
            )
            if not preview_url:
                log.debug(f"  Skipping {asset_id}: no preview image")
                continue

            try:
                albedo_bytes = fetch_bytes(preview_url, BROWSER_HEADERS)
                albedo_key = f"materials/{db_cat}/{asset_id}_preview.png"
                stored_albedo = upload_to_s3(s3, bucket, albedo_key, albedo_bytes, "image/png")
            except Exception as exc:
                log.warning(f"  Failed to download preview for {asset_id}: {exc}")
                continue

            mat = Material(
                id=uuid4(),
                name=name_en,
                category=MaterialCategory[db_cat],
                albedo_map_url=stored_albedo,
                normal_map_url=None,
                roughness_map_url=None,
                metalness_map_url=None,
                tiling_u=1.0,
                tiling_v=1.0,
                is_active=True,
                tags=[q.lower(), db_cat],
            )
            db_session.add(mat)
            count += 1
            log.info(f"  + {name_en} ({db_cat})")

        db_session.flush()

    return count


# ── Poly Pizza model downloader ───────────────────────────────────────────────

def download_polypizza_models(s3, bucket: str, db_session) -> int:
    if not POLY_PIZZA_API_KEY:
        log.warning("[Poly Pizza] POLY_PIZZA_API_KEY not set – skipping 3D models.")
        log.warning("  Get a free key at https://poly.pizza/developers")
        return 0

    from app.models.catalog import FurnitureItem, FurnitureCategory

    headers = {"Authorization": f"Bearer {POLY_PIZZA_API_KEY}"}
    count = 0

    for entry in POLY_PIZZA_QUERIES:
        q = entry["q"]
        db_cat = entry["db_category"]
        log.info(f"[Poly Pizza] Querying: {q} → {db_cat}")

        try:
            url = f"{POLY_PIZZA_BASE}/search?q={q}&limit={MAX_PER_CATEGORY}&type=glb"
            data = fetch_json(url, headers=headers)
        except Exception as exc:
            log.warning(f"  Failed to query Poly Pizza for '{q}': {exc}")
            continue

        results = data.get("results", data.get("objects", []))
        log.info(f"  Found {len(results)} results")

        for obj in results[:MAX_PER_CATEGORY]:
            obj_id = obj.get("ID", obj.get("id", ""))
            title = obj.get("Title", obj.get("name", obj_id))
            glb_url = obj.get("Download", {}).get("glb", obj.get("glb", ""))
            thumbnail_url = obj.get("Thumbnail", obj.get("thumbnail", ""))

            # Dimensions from metadata (cm), fall back to category averages
            scale = obj.get("Scale", 1.0)
            # Poly Pizza models are in meters; convert to cm
            _default_dims = {
                "sofa": (180, 85, 80),
                "chair": (55, 55, 85),
                "table": (120, 75, 75),
                "bed": (160, 200, 50),
                "storage": (100, 45, 180),
                "lighting": (40, 40, 160),
                "decoration": (30, 30, 60),
            }
            w_cm, d_cm, h_cm = _default_dims.get(db_cat, (80, 80, 80))

            if not glb_url:
                log.debug(f"  Skipping {obj_id}: no GLB download URL")
                continue

            try:
                glb_bytes = fetch_bytes(glb_url)
                glb_key = f"models/{db_cat}/{obj_id}.glb"
                glb_stored = upload_to_s3(s3, bucket, glb_key, glb_bytes, "model/gltf-binary")

                thumb_stored = None
                if thumbnail_url:
                    try:
                        thumb_bytes = fetch_bytes(thumbnail_url)
                        ext = "jpg" if "jpg" in thumbnail_url.lower() else "png"
                        thumb_key = f"models/{db_cat}/{obj_id}_thumb.{ext}"
                        thumb_stored = upload_to_s3(
                            s3, bucket, thumb_key, thumb_bytes,
                            "image/jpeg" if ext == "jpg" else "image/png",
                        )
                    except Exception:
                        pass  # Thumbnail is optional
            except Exception as exc:
                log.warning(f"  Failed to download GLB for {obj_id}: {exc}")
                continue

            item = FurnitureItem(
                id=uuid4(),
                name=title,
                category=FurnitureCategory[db_cat],
                width_cm=w_cm,
                depth_cm=d_cm,
                height_cm=h_cm,
                model_url=glb_stored,
                thumbnail_url=thumb_stored,
                description="CC0 model from Poly Pizza",
                is_active=True,
            )
            db_session.add(item)
            count += 1
            log.info(f"  + {title} ({db_cat})")

        db_session.flush()

    return count


# ── Kenney.nl furniture model downloader ─────────────────────────────────────

KENNEY_FURNITURE_ZIP = (
    "https://kenney.nl/media/pages/assets/furniture-kit/"
    "e56d2a9828-1677580847/kenney_furniture-kit.zip"
)

KENNEY_CAT_MAP: Dict[str, tuple] = {
    "sofa": ("sofa", 200, 85, 85),
    "couch": ("sofa", 200, 85, 85),
    "loungeDesign": ("sofa", 90, 85, 85),
    "lounge": ("sofa", 90, 85, 85),
    "chair": ("chair", 55, 55, 85),
    "stool": ("chair", 40, 40, 65),
    "table": ("table", 120, 75, 75),
    "desk": ("table", 140, 70, 75),
    "bed": ("bed", 160, 200, 50),
    "cabinet": ("storage", 90, 45, 120),
    "bookcase": ("storage", 80, 30, 180),
    "shelf": ("storage", 80, 30, 150),
    "wardrobe": ("storage", 100, 55, 200),
    "dresser": ("storage", 90, 50, 130),
    "nightstand": ("storage", 50, 40, 55),
    "drawer": ("storage", 80, 45, 80),
    "kitchen": ("storage", 60, 60, 90),
    "lamp": ("lighting", 35, 35, 160),
    "plant": ("decoration", 35, 35, 80),
    "flower": ("decoration", 25, 25, 50),
    "vase": ("decoration", 20, 20, 40),
    "rug": ("decoration", 150, 200, 2),
    "mirror": ("decoration", 60, 5, 80),
    "television": ("decoration", 80, 10, 50),
    "bear": ("decoration", 30, 30, 60),
    "cushion": ("decoration", 50, 50, 15),
    "bench": ("chair", 120, 45, 50),
}


def download_kenney_models(s3, bucket: str, db_session) -> int:
    import zipfile
    import io
    import re

    from app.models.catalog import FurnitureItem, FurnitureCategory

    log.info("[Kenney] Downloading Kenney Furniture Kit…")
    try:
        zip_bytes = fetch_bytes(KENNEY_FURNITURE_ZIP, {"User-Agent": "Mozilla/5.0"})
    except Exception as exc:
        log.warning(f"  Failed to download Kenney zip: {exc}")
        return 0

    count = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        glb_files = [n for n in zf.namelist() if n.lower().endswith(".glb")]
        log.info(f"  {len(glb_files)} GLB files in archive")

        for glb_path in glb_files:
            name_base = os.path.splitext(os.path.basename(glb_path))[0]
            display_name = "Kenney " + re.sub(r"([A-Z])", r" \1", name_base).strip()

            matched: Optional[tuple] = None
            for kw, info in KENNEY_CAT_MAP.items():
                if kw.lower() in name_base.lower():
                    matched = info
                    break
            if not matched:
                continue

            db_cat, w, d, h = matched

            try:
                glb_data = zf.read(glb_path)
                glb_key = f"models/{db_cat}/kenney_{name_base}.glb"
                model_url = upload_to_s3(s3, bucket, glb_key, glb_data, "model/gltf-binary")

                item = FurnitureItem(
                    id=uuid4(),
                    name=display_name,
                    category=FurnitureCategory[db_cat],
                    width_cm=w, depth_cm=d, height_cm=h,
                    model_url=model_url,
                    description="CC0 model from Kenney.nl",
                    is_active=True,
                )
                db_session.add(item)
                count += 1
                log.info(f"  + {display_name} ({db_cat})")
            except Exception as exc:
                log.warning(f"  Failed for {name_base}: {exc}")

    db_session.flush()
    return count


# ── Main ──────────────────────────────────────────────────────────────────────

async def main():
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.core.database import AsyncSessionLocal

    s3 = get_s3_client()
    bucket = os.environ.get("S3_BUCKET", "homebody")

    # Ensure bucket exists
    try:
        s3.head_bucket(Bucket=bucket)
    except Exception:
        s3.create_bucket(Bucket=bucket)
        log.info(f"Created bucket: {bucket}")

    async with AsyncSessionLocal() as session:
        async with session.begin():
            # SQLAlchemy async sessions don't support sync add/flush directly,
            # so we run the sync download logic in a thread with a sync session.
            pass

    # Use synchronous session for simpler streaming insert
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    sync_url = os.environ["DATABASE_URL"].replace("+asyncpg", "")
    engine = create_engine(sync_url)
    Session = sessionmaker(engine)

    with Session() as session:
        with session.begin():
            mat_count = download_ambientcg_materials(s3, bucket, session)
            kenney_count = download_kenney_models(s3, bucket, session)
            poly_count = download_polypizza_models(s3, bucket, session)

    model_count = kenney_count + poly_count
    log.info(
        f"\nDone! Inserted {mat_count} materials and {model_count} furniture models "
        f"({kenney_count} Kenney + {poly_count} Poly Pizza)."
    )


if __name__ == "__main__":
    asyncio.run(main())

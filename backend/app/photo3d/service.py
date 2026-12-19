import asyncio
import secrets
from io import BytesIO

import httpx
from PIL import Image
from starlette.concurrency import run_in_threadpool

from ..api.jobs import _enqueue, _submit
from ..errors import ApiError
from ..extraction import utc_day
from ..images import normalize_image
from ..jobs import now_iso
from .analyze import (
    CustomFurnitureItem,
    Photo3DPrepResponse,
    analyze_furniture_mock,
    analyze_furniture_openai,
    crop_to_bbox,
)
from .fal_client import generate_3d_fal, remove_background_fal
from .glb_norm import make_mock_glb, normalize_glb


def provider(s):
    if not s.photo3d_enabled or s.photo3d_provider == "disabled":
        return "disabled"
    if s.photo3d_provider == "mock":
        return "mock"
    return "fal" if s.fal_key else "disabled"


def enabled(s):
    mode = provider(s)
    if mode == "disabled":
        raise ApiError(503, "PHOTO3D_DISABLED", "此功能尚未啟用，請先設定 fal.ai 金鑰")
    return mode


def item(row):
    return CustomFurnitureItem(**{k: row[k] for k in CustomFurnitureItem.model_fields})


async def prepare_photo(state, pid, data, filename):
    s = state.settings
    mode = enabled(s)
    png = (
        await run_in_threadpool(
            normalize_image, data, max_pixels=s.max_image_pixels, max_edge=s.max_image_edge
        )
    ).png
    async with httpx.AsyncClient(timeout=s.photo3d_timeout_s) as client:
        if mode == "fal" and s.openai_api_key:
            try:
                a = await analyze_furniture_openai(client, s, png, "image/png")
            except Exception as e:
                raise ApiError(502, "ANALYSIS_FAILED", "無法辨識家具，請稍後再試。") from e
        else:
            a = analyze_furniture_mock(png, filename)
        if not a.found:
            raise ApiError(422, "NO_FURNITURE_FOUND", "照片中找不到明顯的家具，請換一張主體清楚的正面照。")
        clean = await run_in_threadpool(crop_to_bbox, png, a.bbox)
        if mode == "fal":
            try:
                bg = await remove_background_fal(client, s, clean)
                with Image.open(BytesIO(bg), formats=["PNG"]) as image:
                    if image.width * image.height <= s.max_image_pixels:
                        image.verify()
                        clean = bg
            except Exception:
                pass  # Background removal is optional.
    key = "prep_" + secrets.token_hex(12)
    prep = Photo3DPrepResponse(prep_id=key, analysis=a)
    await run_in_threadpool(state.storage.put, pid, key + ".png", clean)
    await run_in_threadpool(state.storage.put, pid, key + ".json", prep.model_dump_json().encode())
    return prep


def prep_image(state, pid, key):
    if not state.storage.exists(pid, key + ".json"):
        raise ApiError(404, "PREP_MISSING", "找不到照片，請重新上傳。")
    return state.storage.get(pid, key + ".png")


async def start_generate_job(request, project, body):
    state = request.app.state
    pid = project["id"]
    s = state.settings
    mode = enabled(s)
    token = request.headers.get("x-account-token")
    png = await run_in_threadpool(prep_image, state, pid, body.prep_id)
    dims = (body.width_mm / 1000, body.height_mm / 1000, body.depth_mm / 1000)

    async def work():
        async with asyncio.timeout(s.photo3d_timeout_s):
            if mode == "mock":
                raw = make_mock_glb(*dims, body.color_hex)
            else:
                async with httpx.AsyncClient(timeout=s.photo3d_timeout_s) as client:
                    raw = await generate_3d_fal(client, s, png)
            norm = await run_in_threadpool(normalize_glb, raw, *dims)
            key = "custom_" + secrets.token_hex(6)
            result = CustomFurnitureItem(
                **body.model_dump(exclude={"prep_id"}),
                id=key,
                created_at=now_iso(),
                model_used=s.fal_3d_model if mode == "fal" else mode,
                vertex_count=norm.vertex_count,
            )

            def save():
                state.storage.put(pid, key + ".glb", norm.glb_bytes)
                state.storage.put(pid, key + ".png", png)
                state.db.create_custom_furniture(
                    dict(
                        result.model_dump(by_alias=False),
                        project_id=pid,
                        glb_key=key + ".glb",
                        thumb_key=key + ".png",
                    )
                )

            await run_in_threadpool(save)
            return {"customFurnitureId": key, "customFurniture": result.model_dump()}

    def reserve_quota():
        # Keep the daily spend counter even when a user deletes a project and its jobs.
        if state.db.count_photo3d_jobs_project(pid) >= s.project_photo3d_limit:
            raise ApiError(429, "PROJECT_QUOTA", "此專案的照片轉 3D 次數已達上限。")
        if state.db.reserve_usage([("photo3d_day", utc_day(), s.daily_photo3d_limit)]):
            raise ApiError(429, "DAILY_QUOTA", "今日照片轉 3D 次數已達上限，請明天再試")

    response = await run_in_threadpool(
        _enqueue,
        request,
        project,
        kind="photo3d",
        feature="photo3d",
        account_token=token,
        idempotency_key=request.headers.get("idempotency-key"),
        input_meta={},
        plan_version=None,
        work=lambda _: work,
        reserve_quota=reserve_quota,
    )
    return await _submit(request, response)

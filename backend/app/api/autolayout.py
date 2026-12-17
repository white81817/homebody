"""Private, metered furniture drafts. No plan mutation or stored model responses."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Header, Request
from starlette.concurrency import run_in_threadpool

from ..errors import ApiError
from ..extraction import seconds_to_utc_midnight, utc_day
from ..plan.autolayout import occupants, solve
from ..plan.schema import PlanV1
from ..plan.validate import scale_confirmed
from ..vision.layout import context
from .models import Charge, LayoutRequest, LayoutResponse
from .routes import Project

router = APIRouter(prefix="/api")
OptHeader = Annotated[str | None, Header()]


def prepare(project, body: LayoutRequest, catalog):
    plan = PlanV1.model_validate_json(project["plan_json"])
    if not plan.rooms:
        raise ApiError(409, "PLAN_EMPTY", "請先儲存含房間的平面圖，再進行自動配置。")
    if plan.extraction and plan.extraction.unit_candidates:
        raise ApiError(409, "MULTI_UNIT", "請先框選單一戶型並重新辨識。")
    if not scale_confirmed(plan):
        raise ApiError(409, "SCALE_NOT_CONFIRMED", "請先以已知長度或室內坪數校正比例並儲存。")
    ids = {room.id for room in plan.rooms}
    selected = set(body.room_ids or ids)
    if not selected <= ids or len(selected) > 50 or (body.room_ids and len(selected) != len(body.room_ids)):
        raise ApiError(422, "INVALID_ROOM_IDS", "請選擇最多 50 個不重複且存在的房間。")
    skipped = []
    rooms = []
    for room in plan.rooms:
        if room.id not in selected:
            continue
        if not body.replace_existing and occupants(plan, room):
            skipped.append(room.id)
        else:
            rooms.append(room)
    items, _ = catalog.search(
        style=None, category=None, q=None, min_price=None, max_price=None, limit=500, offset=0
    )
    return plan, context(plan, body, rooms, items), skipped


@router.post("/projects/{project_id}/autolayout", response_model_exclude_none=True)
async def autolayout(
    project: Project,
    request: Request,
    body: LayoutRequest,
    x_account_token: OptHeader = None,
    idempotency_key: OptHeader = None,
    if_match: OptHeader = None,
) -> LayoutResponse:
    state = request.app.state
    s = state.settings
    pid = project["id"]
    provider = state.layout_provider
    if not s.extraction_enabled:
        raise ApiError(503, "EXTRACTION_DISABLED", "AI 自動配置暫停服務中，請先手動配置家具。")
    if if_match and if_match != f'"{project["version"]}"':
        raise ApiError(409, "VERSION_CONFLICT", "平面圖已更新，請重新載入後再試。")
    await run_in_threadpool(state.limits.ai, request, pid, x_account_token)
    plan, ctx, skipped = await run_in_threadpool(prepare, project, body, state.catalog)
    result = LayoutResponse(
        version=project["version"], variants=[], skipped_rooms=skipped, provider=provider.name
    )
    if not ctx.rooms:
        return result
    meter = state.meter
    account = await run_in_threadpool(meter.require_account, x_account_token)
    res = await run_in_threadpool(
        meter.reserve, account, "autolayout", idempotency_key=idempotency_key, ref=pid
    )
    if res and res.existing:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "此配置請求已處理或正在進行中，不會重複扣點。")
    try:
        async with asyncio.timeout(s.extraction_timeout_s):
            try:
                await asyncio.wait_for(state.layout_slots.acquire(), timeout=s.queue_wait_s)
            except TimeoutError:
                raise ApiError(503, "BUSY", "自動配置需求較多，請稍後再試。", retry_after=30) from None
            try:
                exhausted = await run_in_threadpool(
                    state.db.reserve_usage,
                    [
                        ("layout_project", pid, s.project_extraction_limit),
                        ("layout_day", utc_day(), s.daily_autolayout_limit),
                    ],
                )
                if exhausted == "deleted":
                    raise ApiError(410, "PROJECT_DELETED", "專案已刪除。")
                if exhausted == "layout_project":
                    raise ApiError(429, "PROJECT_QUOTA", "此專案的自動配置次數已達上限，請手動調整家具。")
                if exhausted:
                    raise ApiError(
                        429,
                        "DAILY_QUOTA",
                        "今日自動配置額度已用完，請明天再試。",
                        retry_after=seconds_to_utc_midnight(),
                    )
                proposal = await provider.propose(ctx, s.extraction_timeout_s)
                result.usage = proposal.usage
                result.variants = await run_in_threadpool(solve, plan, ctx, proposal)
            finally:
                state.layout_slots.release()
        current = await run_in_threadpool(state.db.get_project, pid)
        if (
            not current
            or current["version"] != project["version"]
            or current["edit_token_hash"] != project["edit_token_hash"]
        ):
            raise ApiError(409, "VERSION_CONFLICT", "專案已變更，請重新載入後再試。")
        if res:
            if proposal.fallback:
                meter.refund(res, "invalid_output")
            else:
                meter.commit(res)
            result.charge = Charge(
                feature=res.feature,
                credits=res.credits,
                status="refunded" if proposal.fallback else "committed",
                balance=meter.store.balance(res.account_id),
            )
    except TimeoutError:
        meter.refund(res, "timeout")
        raise ApiError(504, "LAYOUT_TIMEOUT", "自動配置逾時，請稍後再試。") from None
    except BaseException:
        meter.refund(res, "failed")
        raise
    state.audit.record(
        "ai.autolayout",
        request=request,
        project_id=pid,
        account_id=res.account_id if res else None,
        fallback=proposal.fallback,
    )
    return result

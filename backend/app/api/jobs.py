"""Async AI jobs: photo/video → 3D reconstruction (owner addition A) and floor
plan → high-quality 3D model (owner addition B), plus private asset download.

Every route requires the project's ``X-Edit-Token``. AI submissions are
metered (``X-Account-Token`` when billing is on; optional ``Idempotency-Key``).
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, Header, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from ..config import Settings
from ..errors import ApiError
from ..extraction import seconds_to_utc_midnight, utc_day
from ..images import PreparedImage, crop_image
from ..plan.schema import PlanV1
from ..plan.validate import scale_confirmed
from ..reconstruction.base import ReconstructionRequest, RoomGeometry
from ..reconstruction.crosscheck import cross_check
from ..reconstruction.media import (
    IMAGE_TYPES,
    VIDEO_TYPES,
    looks_like_video,
    photo_frames,
    to_frame,
    video_frames,
)
from ..reconstruction.service import capture_job, model_job
from ..security.sanitize import clean_text
from .models import Charge, CrossCheck, JobError, JobResponse, JobResult, Model3DRequest
from .routes import Project, UploadParser, _file_response, _upload_stream, new_id, now_iso, require_project

router = APIRouter(prefix="/api", tags=["jobs"])
OptHeader = Annotated[str | None, Header()]

_MULTIPART_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["files"],
                    "properties": {
                        "files": {"type": "array", "items": {"type": "string", "format": "binary"}},
                        "roomName": {"type": "string", "maxLength": 40},
                        "notes": {"type": "string", "maxLength": 500},
                    },
                }
            }
        },
    }
}


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def job_response(request: Request, row: dict[str, Any]) -> JobResponse:
    meter = request.app.state.meter
    inp = json.loads(row["input_json"] or "{}")
    charge = None
    token = request.headers.get("x-account-token")
    wallet = meter.authenticate(token) if token and row["reservation_id"] else None
    if wallet and wallet["id"] == row["account_id"]:
        res = meter.store.get_reservation(row["reservation_id"])
        if res:
            charge = Charge(
                feature=res["feature"],
                credits=res["credits"],
                status=res["status"],
                balance=meter.store.balance(res["account_id"]),
            )
    return JobResponse(
        id=row["id"],
        kind=row["kind"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        frame_count=inp.get("frameCount"),
        plan_version=row["plan_version"],
        result=JobResult.model_validate_json(row["result_json"]) if row["result_json"] else None,
        error=JobError(code=row["error_code"], message=row["error_message"] or "")
        if row["error_code"]
        else None,
        charge=charge,
        status_url=f"/api/projects/{row['project_id']}/jobs/{row['id']}",
    )


def _enqueue(request: Request, project: dict[str, Any], **kwargs) -> JobResponse:
    # Single-process API. Serialize admission (lookup, concurrency check, hold and insert).
    with request.app.state.jobs.admission_lock:
        return _enqueue_locked(request, project, **kwargs)


def _enqueue_locked(
    request: Request,
    project: dict[str, Any],
    *,
    kind: str,
    feature: str,
    account_token: str | None,
    idempotency_key: str | None,
    input_meta: dict[str, Any],
    plan_version: int | None,
    work,
    reserve_quota=None,
) -> JobResponse:
    """Sync (runs in a worker thread): metering + spend guard + job row. Submission happens on the loop."""
    s = _settings(request)
    db, meter = request.app.state.db, request.app.state.meter
    account = meter.require_account(account_token)
    if idempotency_key:
        existing = db.get_job_by_key(project["id"], idempotency_key)
        if existing:
            if existing["kind"] != kind or existing["account_id"] != (account["id"] if account else None):
                raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key 已用於其他操作。")
            return job_response(request, existing)
    if account is not None:
        meter.check_concurrency(account, len(db.active_jobs(account["id"])))
    res = meter.reserve(account, feature, idempotency_key=idempotency_key, ref=project["id"])
    if res is not None and res.existing:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "請使用新的 Idempotency-Key。")
    try:
        exhausted = (
            reserve_quota()
            if reserve_quota
            else db.reserve_usage(
                [
                    ("recon_project", project["id"], s.project_reconstruction_limit),
                    ("recon_day", utc_day(), s.daily_reconstruction_limit),
                ]
            )
        )
        if exhausted:
            if exhausted == "deleted":
                raise ApiError(410, "PROJECT_DELETED", "專案已刪除。")
            if exhausted == "recon_project":
                raise ApiError(429, "PROJECT_QUOTA", "此專案的 3D 重建次數已達上限。")
            raise ApiError(
                429,
                "DAILY_QUOTA",
                "今日 3D 重建額度已用完，請明天再試。",
                retry_after=seconds_to_utc_midnight(),
            )
        now = now_iso()
        job_id = new_id("job_")
        row = db.create_job(
            {
                "id": job_id,
                "project_id": project["id"],
                "kind": kind,
                "status": "queued",
                "account_id": account["id"] if account else None,
                "reservation_id": res.id if res else None,
                "idempotency_key": idempotency_key,
                "plan_version": plan_version,
                "input_json": json.dumps(input_meta, ensure_ascii=False),
                "created_at": now,
                "updated_at": now,
            }
        )
    except KeyError:
        meter.refund(res, "deleted")
        raise ApiError(410, "PROJECT_DELETED", "專案已刪除。") from None
    except BaseException:
        meter.refund(res, "admission_failed")
        raise
    if row.pop("existing"):
        return job_response(request, row)
    request.state.submit = (job_id, res.id if res else None, work(job_id), project["id"])
    request.app.state.audit.record(
        "ai.job",
        request=request,
        project_id=project["id"],
        account_id=account["id"] if account else None,
        kind=kind,
    )
    return job_response(request, row)


async def _submit(request: Request, response: JobResponse) -> JobResponse:
    pending = getattr(request.state, "submit", None)
    if pending:
        job_id, rid, factory, project_id = pending
        request.app.state.jobs.submit(job_id, rid, factory, project_id)
    return response


def _check_enabled(s: Settings) -> None:
    if not s.reconstruction_enabled:
        raise ApiError(503, "RECONSTRUCTION_DISABLED", "3D 重建暫停服務中，您仍可手動繪製與編輯平面。")


def _text_field(form, name: str, limit: int) -> str | None:
    value = form.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ApiError(400, "INVALID_UPLOAD", f"{name} 欄位格式錯誤。")
    if len(value.strip()) > limit:
        raise ApiError(422, "FIELD_TOO_LONG", f"{name} 最多 {limit} 字。")
    # Goes into the model prompt and back into the plan: same sanitising as model output.
    return clean_text(value, limit) or None


@router.post(
    "/projects/{project_id}/reconstructions",
    response_model=JobResponse,
    response_model_exclude_none=True,
    status_code=202,
    openapi_extra=_MULTIPART_DOC,
)
async def create_reconstruction(
    project_id: str,
    request: Request,
    x_edit_token: OptHeader = None,
    x_account_token: OptHeader = None,
    idempotency_key: OptHeader = None,
) -> JobResponse:
    s = _settings(request)
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    _check_enabled(s)
    request.app.state.limits.upload(request, project["id"])
    await run_in_threadpool(request.app.state.limits.ai, request, project["id"], x_account_token)
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "multipart/form-data":
        raise ApiError(415, "UNSUPPORTED_TYPE", "請以 multipart/form-data 的 files 欄位上傳照片或影片。")
    stream = _upload_stream(request, s, s.recon_max_upload_bytes)
    too_many = ApiError(
        400, "INVALID_UPLOAD", f"請上傳 1–{s.recon_max_images} 張照片，或 1 段影片（files 欄位）。"
    )
    try:
        form = await UploadParser(request.headers, stream, max_files=s.recon_max_images, max_fields=4).parse()
    except (MultiPartException, ValueError) as exc:
        raise too_many from exc
    try:
        uploads = [u for u in form.getlist("files") if isinstance(u, UploadFile)]
        room_name = _text_field(form, "roomName", 40)
        notes = _text_field(form, "notes", 500)
        blobs = [(u.content_type or "", await u.read()) for u in uploads]
    finally:
        await form.close()
    if not blobs or any(not data for _, data in blobs):
        raise too_many
    is_video = [t in VIDEO_TYPES or looks_like_video(d) for t, d in blobs]
    if any(is_video):
        if len(blobs) != 1:
            raise ApiError(400, "INVALID_UPLOAD", "影片請單獨上傳一段，不要與照片混合。")
        frames, duration = await run_in_threadpool(
            video_frames,
            blobs[0][1],
            ffmpeg_bin=s.ffmpeg_bin,
            ffprobe_bin=s.ffprobe_bin,
            max_seconds=s.recon_max_video_seconds,
            count=s.recon_video_frames,
            deny_read=[s.data_dir],
            max_pixels=s.max_image_pixels,
            max_edge=s.recon_frame_edge,
        )
        mode, kind, feature = "video", "video_3d", "video_to_3d"
        meta: dict[str, Any] = {"mode": mode, "frameCount": len(frames), "durationS": round(duration, 2)}
    else:
        if any(t and t not in IMAGE_TYPES and t != "application/octet-stream" for t, _ in blobs):
            raise ApiError(415, "UNSUPPORTED_TYPE", "僅支援 PNG、JPEG、WebP 照片或 MP4/MOV/WebM 影片。")
        frames = await run_in_threadpool(
            photo_frames, [d for _, d in blobs], max_pixels=s.max_image_pixels, max_edge=s.recon_frame_edge
        )
        mode, kind, feature = "photos", "photos_3d", "photo_to_3d"
        meta = {"mode": mode, "frameCount": len(frames)}
    if room_name:
        meta["roomName"] = room_name
    req = ReconstructionRequest(mode=mode, frames=frames, room_name=room_name, notes=notes)  # type: ignore[arg-type]
    runner = request.app.state.jobs

    def work(job_id: str):
        return lambda: capture_job(runner, job_id=job_id, project_id=project["id"], req=req)

    resp = await run_in_threadpool(
        _enqueue,
        request,
        project,
        kind=kind,
        feature=feature,
        account_token=x_account_token,
        idempotency_key=idempotency_key,
        input_meta=meta,
        plan_version=None,
        work=work,
    )
    return await _submit(request, resp)


@router.post(
    "/projects/{project_id}/model3d",
    response_model=JobResponse,
    response_model_exclude_none=True,
    status_code=202,
)
async def create_model3d(
    project_id: str,
    request: Request,
    body: Annotated[Model3DRequest | None, Body()] = None,
    x_edit_token: OptHeader = None,
    x_account_token: OptHeader = None,
    idempotency_key: OptHeader = None,
) -> JobResponse:
    s = _settings(request)
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    _check_enabled(s)
    await run_in_threadpool(request.app.state.limits.ai, request, project["id"], x_account_token)
    body = body or Model3DRequest()
    if body.plan is not None and body.plan.id != project["id"]:
        raise ApiError(422, "PLAN_ID_MISMATCH", "平面資料與專案不符。")
    saved = PlanV1.model_validate_json(project["plan_json"])
    plan = body.plan or saved
    for candidate in (saved, plan) if body.plan else (saved,):
        if not candidate.walls and not candidate.rooms:
            raise ApiError(409, "PLAN_EMPTY", "請先儲存含牆面或房間的平面圖，再建立 3D 模型。")
        if candidate.extraction and candidate.extraction.unit_candidates:
            raise ApiError(409, "MULTI_UNIT", "請先框選單一戶型並重新辨識。")
        if not scale_confirmed(candidate):
            raise ApiError(
                409, "SCALE_NOT_CONFIRMED", "請先以已知長度或室內坪數校正比例並儲存，再建立 3D 模型。"
            )
    plan_version = None if body.plan is not None else project["version"]
    frames = []
    if body.use_image and project["image_id"] and plan.source:
        if (plan.source.image_id, plan.source.width_px, plan.source.height_px) != (
            project["image_id"],
            project["image_width"],
            project["image_height"],
        ):
            raise ApiError(409, "IMAGE_CHANGED", "底圖已更換，請重新辨識或關閉附圖。")
        png = await run_in_threadpool(
            request.app.state.storage.get, project["id"], f"{project['image_id']}.png"
        )
        img = PreparedImage(png, project["image_width"], project["image_height"], project["image_sha256"])
        if plan.source and plan.source.crop:
            img = await run_in_threadpool(crop_image, img, plan.source.crop)
        frames.append(to_frame(img, jpeg=False))
    req = ReconstructionRequest(
        mode="floorplan", frames=frames, plan=plan.model_dump(by_alias=True, exclude_none=True)
    )
    runner = request.app.state.jobs

    def work(job_id: str):
        return lambda: model_job(
            runner, job_id=job_id, project_id=project["id"], req=req, plan=plan, plan_version=plan_version
        )

    resp = await run_in_threadpool(
        _enqueue,
        request,
        project,
        kind="floorplan_3d",
        feature="astra_model",
        account_token=x_account_token,
        idempotency_key=idempotency_key,
        input_meta={"mode": "floorplan", "frameCount": len(frames), "draftPlan": body.plan is not None},
        plan_version=plan_version,
        work=work,
    )
    return await _submit(request, resp)


@router.get("/projects/{project_id}/jobs", response_model=list[JobResponse], response_model_exclude_none=True)
def list_jobs(project: Project, request: Request, response: Response) -> list[JobResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    return [job_response(request, r) for r in request.app.state.db.list_jobs(project["id"])]


@router.get(
    "/projects/{project_id}/jobs/{job_id}", response_model=JobResponse, response_model_exclude_none=True
)
def get_job(project: Project, job_id: str, request: Request, response: Response) -> JobResponse:
    row = request.app.state.db.get_job(project["id"], job_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "找不到此工作。")
    response.headers["Cache-Control"] = "private, no-store"
    return job_response(request, row)


@router.post(
    "/projects/{project_id}/jobs/{job_id}/crosscheck",
    response_model=CrossCheck,
    response_model_exclude_none=True,
)
def recheck(project: Project, job_id: str, request: Request) -> CrossCheck:
    """Re-run the (free, deterministic) cross-check against the *current saved* plan."""
    db, storage, s = request.app.state.db, request.app.state.storage, _settings(request)
    row = db.get_job(project["id"], job_id)
    if row is None or row["kind"] != "floorplan_3d":
        raise ApiError(404, "NOT_FOUND", "找不到此 3D 模型工作。")
    if row["status"] != "succeeded":
        raise ApiError(409, "JOB_NOT_DONE", "3D 模型尚未完成。")
    plan = PlanV1.model_validate_json(project["plan_json"])
    if not plan.walls:
        raise ApiError(409, "NO_PLAN", "目前儲存的平面沒有牆，無法比對。")
    geometry, glb = None, None
    for asset in db.job_assets(job_id):
        data = storage.get(project["id"], asset["filename"])
        if asset["kind"] == "geometry_json":
            geometry = RoomGeometry.model_validate_json(data)
        elif asset["kind"] == "glb":
            glb = data  # last one wins (Blender-rendered GLB is stored after the provider's)
    return cross_check(
        plan,
        geometry,
        glb,
        tolerance_pct=s.model_crosscheck_tolerance_pct,
        tolerance_mm=s.model_crosscheck_tolerance_mm,
        plan_version=project["version"],
    )


@router.get("/projects/{project_id}/assets/{asset_id}")
def get_asset(project: Project, asset_id: str, request: Request) -> Response:
    row = request.app.state.db.get_asset(project["id"], asset_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "找不到此檔案。")
    return _file_response(request, project, row["id"], row["filename"])

"""HTTP API under /api. Every /projects/{id} route requires ``X-Edit-Token``."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import time
from collections import defaultdict, deque
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..config import Settings
from ..db import Database
from ..errors import ApiError
from ..extraction import ExtractionService
from ..images import ALLOWED_CONTENT_TYPES, PreparedImage, normalize_image
from ..plan.postprocess import Calibration, postprocess
from ..plan.schema import SCHEMA_ID, PlanV1, empty_plan
from ..plan.validate import output_issues
from ..reconstruction.blender import blender_available
from ..reconstruction.media import ffmpeg_available
from ..scans import import_scan
from ..storage import LocalStorage
from ..vision.base import PROMPT_VERSION
from ..vision.raw import RawExtraction
from .models import (
    Charge,
    ConfigResponse,
    CreateProjectRequest,
    CreateProjectResponse,
    ExtractRequest,
    ExtractResponse,
    HealthResponse,
    ImageInfo,
    LimitsInfo,
    ProjectResponse,
    ReconstructionConfig,
    SaveProjectRequest,
    SaveProjectResponse,
    ScanResponse,
)

router = APIRouter(prefix="/api")
_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class RateLimiter:
    """In-memory sliding window per key (good enough for one process)."""

    def __init__(self, limit: int, window_s: float):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


# --- dependencies ---------------------------------------------------------


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_storage(request: Request) -> LocalStorage:
    return request.app.state.storage


def require_project(
    project_id: str,
    request: Request,
    x_edit_token: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    if not _ID.match(project_id):
        raise ApiError(404, "NOT_FOUND", "找不到此專案。")
    if not x_edit_token:
        raise ApiError(401, "AUTH_REQUIRED", "需要專案編輯權杖。")
    row = request.app.state.db.get_project(project_id)
    # Same response for "missing" and "wrong token": no existence oracle.
    if row is None or not hmac.compare_digest(row["edit_token_hash"], token_hash(x_edit_token)):
        raise ApiError(404, "NOT_FOUND", "找不到此專案。")
    return row


Project = Annotated[dict[str, Any], Depends(require_project)]


def _image_info(row: dict[str, Any]) -> ImageInfo | None:
    if not row["image_id"]:
        return None
    return ImageInfo(
        id=row["image_id"], width=row["image_width"], height=row["image_height"], sha256=row["image_sha256"]
    )


# --- system ---------------------------------------------------------------


@router.get("/health", response_model=HealthResponse)
def health(request: Request, response: Response) -> HealthResponse:
    db_ok = request.app.state.db.ping()
    storage_ok = request.app.state.storage.writable()
    ok = db_ok and storage_ok
    if not ok:
        response.status_code = 503
    return HealthResponse(status="ok" if ok else "degraded", db=db_ok, storage=storage_ok)


@router.get("/config", response_model=ConfigResponse)
def config(request: Request) -> ConfigResponse:
    s: Settings = request.app.state.settings
    p = request.app.state.provider
    rp = request.app.state.reconstruction_provider
    return ConfigResponse(
        schema_id=SCHEMA_ID,
        provider=p.name,
        model=p.model,
        extraction_enabled=s.extraction_enabled,
        access_code_required=s.access_code is not None,
        retention_days=s.retention_days,
        limits=LimitsInfo(
            max_upload_bytes=s.max_upload_bytes,
            max_image_pixels=s.max_image_pixels,
            max_image_edge=s.max_image_edge,
            project_extraction_limit=s.project_extraction_limit,
            daily_extraction_limit=s.daily_extraction_limit,
            extraction_timeout_s=s.extraction_timeout_s,
        ),
        reconstruction=ReconstructionConfig(
            enabled=s.reconstruction_enabled,
            provider=rp.name,
            model=rp.model,
            video_supported=ffmpeg_available(s.ffmpeg_bin, s.ffprobe_bin),
            blender_enabled=blender_available(s.blender_bin),
            max_images=s.recon_max_images,
            max_video_seconds=s.recon_max_video_seconds,
            max_upload_bytes=s.recon_max_upload_bytes,
        ),
        billing_enabled=s.billing_enabled,
    )


# --- projects -------------------------------------------------------------


@router.post("/projects", response_model=CreateProjectResponse, status_code=201)
def create_project(
    request: Request,
    body: Annotated[CreateProjectRequest | None, Body()] = None,
    x_access_code: Annotated[str | None, Header()] = None,
    x_account_token: Annotated[str | None, Header()] = None,
) -> CreateProjectResponse:
    s: Settings = request.app.state.settings
    if s.access_code is not None and not (
        x_access_code and hmac.compare_digest(x_access_code, s.access_code.get_secret_value())
    ):
        raise ApiError(403, "ACCESS_CODE_REQUIRED", "需要有效的邀請碼才能建立專案。")
    ip = request.client.host if request.client else "unknown"
    if not request.app.state.create_limiter.allow(ip):
        raise ApiError(429, "RATE_LIMITED", "建立專案過於頻繁，請稍後再試。", retry_after=600)
    body = body or CreateProjectRequest()
    # Optional owner wallet; the project itself stays anonymous (edit token).
    account = request.app.state.meter.authenticate(x_account_token)
    pid = secrets.token_urlsafe(12)
    token = secrets.token_urlsafe(32)
    now = now_iso()
    plan = empty_plan(pid, body.name, now)
    request.app.state.db.create_project(
        pid, body.name, token_hash(token), plan.to_json(), now, account["id"] if account else None
    )
    return CreateProjectResponse(id=pid, edit_token=token, version=1)


@router.get("/projects/{project_id}", response_model=ProjectResponse, response_model_exclude_none=True)
def get_project(project: Project, response: Response) -> ProjectResponse:
    response.headers["Cache-Control"] = "private, no-store"
    plan = PlanV1.model_validate_json(project["plan_json"])
    return ProjectResponse(
        id=project["id"],
        name=project["name"],
        version=project["version"],
        plan=plan,
        image=_image_info(project),
        has_extraction=project["raw_json"] is not None,
        issues=output_issues(plan),
    )


@router.put("/projects/{project_id}", response_model=SaveProjectResponse)
def save_project(project: Project, body: SaveProjectRequest, request: Request) -> SaveProjectResponse:
    if body.plan.id != project["id"]:
        raise ApiError(422, "PLAN_ID_MISMATCH", "平面資料與專案不符。")
    ids = {item.catalog_id for item in body.plan.furniture or []}
    if ids and not request.app.state.catalog.contains_all(ids):
        raise ApiError(422, "UNKNOWN_CATALOG_ID", "找不到家具目錄中的項目。")
    version, plan = _save(project, body.plan, body.version, request)
    return SaveProjectResponse(version=version, issues=output_issues(plan))


def _save(project: dict, plan: PlanV1, version: int, request: Request) -> tuple[int, PlanV1]:
    now = now_iso()
    plan = plan.model_copy(update={"meta": plan.meta.model_copy(update={"updated_at": now})})
    plan_json = plan.to_json()
    if len(plan_json.encode()) > request.app.state.settings.max_plan_bytes:
        raise ApiError(413, "PLAN_TOO_LARGE", "平面資料過大。")
    new_version = request.app.state.db.save_plan(
        project["id"], version, plan_json, plan.name or project["name"], now
    )
    if new_version is None:
        current = request.app.state.db.get_project(project["id"])
        raise ApiError(
            409,
            "VERSION_CONFLICT",
            "此專案已在其他視窗被修改。請先下載您目前的版本，再重新載入。",
            extra={"currentVersion": current["version"] if current else None},
        )
    return new_version, plan


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project: Project, request: Request) -> Response:
    request.app.state.db.delete_project(project["id"])
    request.app.state.storage.delete_project(project["id"])
    return Response(status_code=204)


# --- bounded uploads ------------------------------------------------------


async def _upload_stream(request: Request, s: Settings, limit: int | None = None):
    limit = s.max_upload_bytes if limit is None else limit
    declared = request.headers.get("content-length")
    too_large = ApiError(413, "UPLOAD_TOO_LARGE", f"檔案超過 {limit // (1024 * 1024)} MB 上限。")
    if declared and declared.isdigit() and (len(declared) > 20 or int(declared) > limit):
        raise too_large
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise too_large
        yield chunk


async def _upload_bytes(request: Request, s: Settings, *, multipart: bool = False) -> bytes:
    stream = _upload_stream(request, s)
    if multipart:
        try:
            form = await MultiPartParser(request.headers, stream, max_files=1, max_fields=0).parse()
        except (MultiPartException, ValueError) as exc:
            raise ApiError(400, "INVALID_UPLOAD", "請以 file 欄位上傳單一掃描檔案。") from exc
        try:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise ApiError(400, "INVALID_UPLOAD", "請以 file 欄位上傳單一掃描檔案。")
            data = await upload.read()
        finally:
            await form.close()
    else:
        data = b"".join([chunk async for chunk in stream])
    if not data:
        raise ApiError(400, "EMPTY_UPLOAD", "沒有收到檔案。")
    return data


@router.post(
    "/projects/{project_id}/scan",
    response_model=ScanResponse,
    response_model_exclude_none=True,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                },
            },
        }
    },
)
async def upload_scan(
    project: Project,
    request: Request,
    response: Response,
    version: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> ScanResponse:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype not in {
        "",
        "application/octet-stream",
        "multipart/form-data",
        "application/json",
        "application/zip",
        "model/vnd.usdz+zip",
        "model/gltf-binary",
        "model/obj",
        "text/plain",
    }:
        raise ApiError(415, "UNSUPPORTED_TYPE", "請上傳 RoomPlan JSON、USDZ、OBJ 或 GLB。")
    data = await _upload_bytes(request, request.app.state.settings, multipart=ctype == "multipart/form-data")

    def convert_and_save():
        current = PlanV1.model_validate_json(project["plan_json"])
        plan = import_scan(data, current, now_iso())
        saved, plan = _save(project, plan, project["version"] if version is None else version, request)
        return ScanResponse(plan=plan, version=saved, issues=output_issues(plan), warnings=plan.scan.warnings)

    response.headers["Cache-Control"] = "private, no-store"
    return await run_in_threadpool(convert_and_save)


@router.put("/projects/{project_id}/image", response_model=ImageInfo)
async def upload_image(
    project_id: str, request: Request, x_edit_token: Annotated[str | None, Header()] = None
) -> ImageInfo:
    s: Settings = request.app.state.settings
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype not in ALLOWED_CONTENT_TYPES:
        raise ApiError(415, "UNSUPPORTED_TYPE", "僅支援 PNG、JPEG 或 WebP 圖片。")
    data = await _upload_bytes(request, s)
    prepared = await run_in_threadpool(
        normalize_image, data, max_pixels=s.max_image_pixels, max_edge=s.max_image_edge
    )
    image_id = secrets.token_hex(8)
    storage: LocalStorage = request.app.state.storage
    db: Database = request.app.state.db
    await run_in_threadpool(storage.put, project["id"], f"{image_id}.png", prepared.png)
    try:
        old = await run_in_threadpool(
            db.set_image, project["id"], image_id, prepared.sha256, prepared.width, prepared.height, now_iso()
        )
    except BaseException:
        await run_in_threadpool(storage.delete, project["id"], f"{image_id}.png")
        raise
    if old:
        await run_in_threadpool(storage.delete, project["id"], f"{old}.png")
    return ImageInfo(id=image_id, width=prepared.width, height=prepared.height, sha256=prepared.sha256)


@router.get("/projects/{project_id}/image")
def get_image(project: Project, request: Request) -> Response:
    if not project["image_id"]:
        raise ApiError(404, "NO_IMAGE", "此專案尚未上傳平面圖。")
    data = request.app.state.storage.get(project["id"], f"{project['image_id']}.png")
    return Response(data, media_type="image/png", headers={"Cache-Control": "private, no-store"})


# --- extraction -----------------------------------------------------------


@router.post(
    "/projects/{project_id}/extract", response_model=ExtractResponse, response_model_exclude_none=True
)
async def extract(
    project_id: str,
    request: Request,
    body: Annotated[ExtractRequest | None, Body()] = None,
    x_edit_token: Annotated[str | None, Header()] = None,
    x_account_token: Annotated[str | None, Header()] = None,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> ExtractResponse:
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    if not project["image_id"]:
        raise ApiError(409, "NO_IMAGE", "請先上傳平面圖。")
    body = body or ExtractRequest()
    db: Database = request.app.state.db
    service: ExtractionService = request.app.state.service
    sha = project["image_sha256"]
    stored = json.loads(project["raw_json"]) if project["raw_json"] else None
    if stored and stored.get("imageSha256") != sha:
        stored = None
    wants_replay = body.calibration is not None or body.units is not None

    cached = replayed = False
    charge: Charge | None = None
    if wants_replay and stored:
        raw = RawExtraction.model_validate(stored["raw"])
        provider_name, model = stored["provider"], stored["model"]
        origin = tuple(stored["originPx"])
        replayed = True
    else:
        png = await run_in_threadpool(
            request.app.state.storage.get, project["id"], f"{project['image_id']}.png"
        )
        image = PreparedImage(
            png=png, width=project["image_width"], height=project["image_height"], sha256=sha
        )
        raw, cached, charge = await _metered_raw(
            request, service, project, image, x_account_token, idempotency_key
        )
        provider_name, model = service.provider.name, service.provider.model
        origin = tuple(stored["originPx"]) if stored else None

    current = PlanV1.model_validate_json(project["plan_json"])
    calibration = None
    if body.calibration is not None:
        c = body.calibration
        if ((c.a.x - c.b.x) ** 2 + (c.a.y - c.b.y) ** 2) ** 0.5 < 20:
            raise ApiError(422, "CALIBRATION_TOO_SHORT", "校正的兩點距離太近，請選擇較長的已知尺寸。")
        calibration = Calibration(a=(c.a.x, c.a.y), b=(c.b.x, c.b.y), length_mm=c.length_mm)
    now = now_iso()
    result = await run_in_threadpool(
        lambda: postprocess(
            raw,
            image_width=project["image_width"],
            image_height=project["image_height"],
            image_id=project["image_id"],
            image_sha256=sha,
            provider=provider_name,
            model=model,
            prompt_version=PROMPT_VERSION,
            plan_id=project["id"],
            name=project["name"],
            created_at=current.meta.created_at,
            now=now,
            defaults=current.defaults,
            calibration=calibration,
            units=body.units,
            origin_px=origin,  # type: ignore[arg-type]
        )
    )
    if not replayed:
        record = {
            "imageSha256": sha,
            "provider": provider_name,
            "model": model,
            "promptVersion": PROMPT_VERSION,
            "originPx": list(result.origin_px),
            "raw": raw.model_dump(mode="json"),
        }
        await run_in_threadpool(db.set_raw, project["id"], sha, json.dumps(record))
    plan = result.plan
    assert plan.extraction is not None
    return ExtractResponse(
        plan=plan,
        warnings=plan.extraction.warnings,
        needs_calibration=plan.extraction.needs_calibration,
        issues=output_issues(plan),
        cached=cached,
        replayed=replayed,
        charge=charge,
    )


async def _metered_raw(
    request: Request,
    service: ExtractionService,
    project: dict[str, Any],
    image: PreparedImage,
    account_token: str | None,
    idempotency_key: str | None,
) -> tuple[RawExtraction, bool, Charge | None]:
    """Credits: reserve before the spend guard, refund on failure or cache hit, else commit."""
    meter = request.app.state.meter
    if not request.app.state.settings.extraction_enabled:
        raise ApiError(503, "EXTRACTION_DISABLED", "影像辨識暫停服務中，您仍可手動繪製與編輯平面。")
    account = await run_in_threadpool(meter.require_account, account_token)
    res = await run_in_threadpool(
        meter.reserve, account, "floorplan_extract", idempotency_key=idempotency_key, ref=project["id"]
    )
    if res is not None and res.existing and res.status != "held":
        res = None  # this idempotency key was already settled: never charge twice
    try:
        raw, cached = await service.get_raw(project["id"], image)
    except BaseException:
        meter.refund(res, "failed")  # sync on purpose: must also run when cancelled
        raise
    if res is None:
        return raw, cached, None
    if cached:
        await run_in_threadpool(meter.refund, res, "cache_hit")
    else:
        await run_in_threadpool(meter.commit, res)
    status = "refunded" if cached else "committed"
    balance = await run_in_threadpool(meter.store.balance, res.account_id)
    return raw, cached, Charge(feature=res.feature, credits=res.credits, status=status, balance=balance)

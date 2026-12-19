"""HTTP API under /api. Every /projects/{id} route requires ``X-Edit-Token``
(header only — never a query parameter). The one header-less download is
``GET /api/files/{projectId}/{fileId}?exp=&sig=``: a short-lived HMAC-signed
URL bound to the project, the file and the current edit token."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..billing.ledger import Reservation
from ..config import Settings
from ..db import Database
from ..errors import ApiError
from ..extraction import ExtractionService
from ..images import ALLOWED_CONTENT_TYPES, PreparedImage, crop_image, normalize_image
from ..plan.postprocess import AreaTarget, Calibration, postprocess
from ..plan.schema import MAX_COORD, SCHEMA_ID, Crop, PlanV1, empty_plan
from ..plan.validate import output_issues
from ..reconstruction.blender import blender_available
from ..reconstruction.media import ffmpeg_available
from ..scans import import_scan
from ..security.ratelimit import client_ip
from ..storage import LocalStorage
from ..vision.base import PROMPT_VERSION
from ..vision.raw import RawExtraction, translate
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
    PrivacyResponse,
    ProjectResponse,
    ReconstructionConfig,
    RotateTokenResponse,
    SaveProjectRequest,
    SaveProjectResponse,
    ScanResponse,
    SignedLinkRequest,
    SignedLinkResponse,
)

router = APIRouter(prefix="/api")
_ID = re.compile(r"^[A-Za-z0-9_-]{8,40}$")
_FILE_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_SIG = re.compile(r"^[A-Za-z0-9_-]{43}$")
PRIVACY_VERSION = "2026-12-17"


def new_id(prefix: str = "") -> str:
    """128-bit random identifiers: unguessable, never sequential."""
    return prefix + secrets.token_hex(16)


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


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
        request.app.state.audit.record("auth.project", "denied", request=request)
        raise ApiError(404, "NOT_FOUND", "找不到此專案。")
    now = dt.datetime.now(dt.UTC)
    hour_ago = (now - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    request.app.state.db.touch_project(row["id"], now.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), hour_ago)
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
            daily_autolayout_limit=s.daily_autolayout_limit,
            extraction_timeout_s=s.extraction_timeout_s,
        ),
        reconstruction=ReconstructionConfig(
            enabled=s.reconstruction_enabled,
            provider=rp.name,
            model=rp.model,
            video_supported=ffmpeg_available(s.ffmpeg_bin, s.ffprobe_bin),
            blender_enabled=s.blender_allowed and blender_available(s.blender_bin),
            max_images=s.recon_max_images,
            max_video_seconds=s.recon_max_video_seconds,
            max_upload_bytes=s.recon_max_upload_bytes,
        ),
        billing_enabled=s.billing_enabled,
    )


@router.get("/privacy", response_model=PrivacyResponse)
def privacy(request: Request) -> PrivacyResponse:
    """個資法 notice for the frontend (also docs/PRIVACY_zh-TW.md)."""
    s: Settings = request.app.state.settings
    path = Path(s.privacy_notice_file)
    markdown = path.read_text(encoding="utf-8") if path.is_file() else ""
    providers = {request.app.state.provider.name, request.app.state.reconstruction_provider.name} - {"mock"}
    return PrivacyResponse(
        version=PRIVACY_VERSION,
        retention_days=s.retention_days,
        account_retention_days=s.account_retention_days,
        ai_providers=sorted(providers),
        markdown=markdown,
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
    if s.access_code is not None and not request.app.state.limits.invite.allow(client_ip(request)):
        raise ApiError(429, "RATE_LIMITED", "邀請碼嘗試過於頻繁。", retry_after=600)
    if s.access_code is not None and not (
        x_access_code
        and hmac.compare_digest(x_access_code.encode(), s.access_code.get_secret_value().encode())
    ):
        raise ApiError(403, "ACCESS_CODE_REQUIRED", "需要有效的邀請碼才能建立專案。")
    if not request.app.state.limits.create_project.allow("ip:" + client_ip(request)):
        raise ApiError(429, "RATE_LIMITED", "建立專案過於頻繁，請稍後再試。", retry_after=600)
    body = body or CreateProjectRequest()
    # Optional owner wallet; the project itself stays anonymous (edit token).
    account = request.app.state.meter.authenticate(x_account_token)
    pid = secrets.token_urlsafe(16)
    token = secrets.token_urlsafe(32)
    now = now_iso()
    plan = empty_plan(pid, body.name, now)
    request.app.state.db.create_project(
        pid, body.name, token_hash(token), plan.to_json(), now, account["id"] if account else None
    )
    request.app.state.audit.record(
        "project.create", request=request, project_id=pid, account_id=account["id"] if account else None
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
    if any(key.startswith("custom_") for key in ids):
        ids.difference_update(row["id"] for row in request.app.state.db.list_custom_furniture(project["id"]))
        # Keep already placed footprints editable after their model has been deleted.
        previous = PlanV1.model_validate_json(project["plan_json"])
        ids.difference_update(
            f.catalog_id for f in previous.furniture or [] if f.catalog_id.startswith("custom_")
        )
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
async def delete_project(
    project_id: str, request: Request, x_edit_token: Annotated[str | None, Header()] = None
) -> Response:
    """Deletes the project row, plan, image, observations, extraction cache entries, usage
    counters, jobs, assets and files; running jobs for it are cancelled (and refunded)."""
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    await delete_project_data(request.app.state, project["id"])
    request.app.state.audit.record("project.delete", request=request, project_id=project["id"])
    return Response(status_code=204)


async def delete_project_data(state, pid: str) -> None:
    await state.jobs.cancel_project(pid)
    await run_in_threadpool(state.db.delete_project, pid)
    await run_in_threadpool(state.storage.delete_project, pid)


@router.post("/projects/{project_id}/token", response_model=RotateTokenResponse)
def rotate_token(project: Project, request: Request) -> RotateTokenResponse:
    """Issue a new edit token and revoke the old one (and every signed link made with it)."""
    token = secrets.token_urlsafe(32)
    if not request.app.state.db.set_token_hash(project["id"], project["edit_token_hash"], token_hash(token)):
        raise ApiError(409, "TOKEN_CHANGED", "權杖已被更新，請重新載入。")
    request.app.state.audit.record("project.token_rotate", request=request, project_id=project["id"])
    return RotateTokenResponse(edit_token=token)


# --- short-lived signed download links ------------------------------------------


def _link_target(request: Request, project: dict[str, Any], file_id: str | None) -> tuple[str, str]:
    """(file id, storage name) for the image (file_id None or == image id) or an asset of this project."""
    if file_id is None or file_id == project["image_id"]:
        if not project["image_id"]:
            raise ApiError(404, "NO_IMAGE", "此專案尚未上傳平面圖。")
        return project["image_id"], f"{project['image_id']}.png"
    asset = request.app.state.db.get_asset(project["id"], file_id)
    if asset is None:
        raise ApiError(404, "NOT_FOUND", "找不到此檔案。")
    return asset["id"], asset["filename"]


@router.post("/projects/{project_id}/links", response_model=SignedLinkResponse, status_code=201)
def create_link(
    project: Project, request: Request, body: Annotated[SignedLinkRequest | None, Body()] = None
) -> SignedLinkResponse:
    """A URL usable without the header (e.g. <img src>, GLTFLoader) for ``SIGNED_URL_TTL_S`` seconds."""
    s: Settings = request.app.state.settings
    file_id, _ = _link_target(request, project, body.asset_id if body else None)
    sig, exp = request.app.state.keys.sign(
        project["id"], f"{file_id}\0{project['edit_token_hash']}", s.signed_url_ttl_s
    )
    request.app.state.audit.record("file.link", request=request, project_id=project["id"])
    return SignedLinkResponse(url=f"/api/files/{project['id']}/{file_id}?exp={exp}&sig={sig}", expires_at=exp)


@router.get("/files/{project_id}/{file_id}")
def download_signed(
    project_id: str,
    file_id: str,
    request: Request,
    exp: Annotated[int, Query(ge=0, le=2**40)],
    sig: Annotated[str, Query(max_length=64)],
) -> Response:
    s: Settings = request.app.state.settings
    denied = ApiError(403, "LINK_INVALID", "下載連結無效或已過期，請重新開啟。")
    if not (_ID.match(project_id) and _FILE_ID.match(file_id) and _SIG.match(sig)):
        raise denied
    row = request.app.state.db.get_project(project_id)
    ok = row is not None and request.app.state.keys.verify(
        project_id, f"{file_id}\0{row['edit_token_hash']}", exp, sig, s.signed_url_ttl_s
    )
    if not ok:
        request.app.state.audit.record("file.download", "denied", request=request)
        raise denied
    assert row is not None
    file_id, name = _link_target(request, row, file_id)
    return _file_response(request, row, file_id, name)


def _file_response(request: Request, project: dict[str, Any], file_id: str, name: str) -> Response:
    data = request.app.state.storage.get(project["id"], name)
    if file_id == project["image_id"]:
        media, disposition = "image/png", "inline"
    else:
        asset = request.app.state.db.get_asset(project["id"], file_id)
        media = asset["content_type"]
        disposition = "inline" if asset["kind"] in ("glb", "geometry_json") else "attachment"
    return Response(
        data,
        media_type=media,
        headers={
            "Cache-Control": "private, no-store",
            # Server-generated name only (never the uploader's filename).
            "Content-Disposition": f'{disposition}; filename="{Path(name).name}"',
        },
    )


# --- bounded uploads ------------------------------------------------------


class UploadParser(MultiPartParser):
    """Starlette's field size limit does not cover accumulating multipart headers."""

    header_bytes = 0

    def _count(self, size: int) -> None:
        self.header_bytes += size
        if self.header_bytes > 64 * 1024:
            raise MultiPartException("headers too large")

    def on_header_field(self, data, start, end):
        self._count(end - start + 1)
        super().on_header_field(data, start, end)

    def on_header_value(self, data, start, end):
        self._count(end - start)
        super().on_header_value(data, start, end)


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
            form = await UploadParser(request.headers, stream, max_files=1, max_fields=0).parse()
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
    request.app.state.limits.upload(request, project["id"])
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
    result = await run_in_threadpool(convert_and_save)
    request.app.state.audit.record(
        "scan.import",
        request=request,
        project_id=project["id"],
        format=result.plan.scan.format,
        bytes=len(data),
    )
    return result


@router.put("/projects/{project_id}/image", response_model=ImageInfo)
async def upload_image(
    project_id: str, request: Request, x_edit_token: Annotated[str | None, Header()] = None
) -> ImageInfo:
    s: Settings = request.app.state.settings
    project = await run_in_threadpool(require_project, project_id, request, x_edit_token)
    request.app.state.limits.upload(request, project["id"])
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype not in ALLOWED_CONTENT_TYPES:
        raise ApiError(415, "UNSUPPORTED_TYPE", "僅支援 PNG、JPEG 或 WebP 圖片。")
    data = await _upload_bytes(request, s)
    prepared = await run_in_threadpool(
        normalize_image, data, max_pixels=s.max_image_pixels, max_edge=s.max_image_edge
    )
    image_id = new_id()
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
    request.app.state.audit.record("image.upload", request=request, project_id=project["id"], bytes=len(data))
    return ImageInfo(id=image_id, width=prepared.width, height=prepared.height, sha256=prepared.sha256)


@router.get("/projects/{project_id}/image")
def get_image(project: Project, request: Request) -> Response:
    file_id, name = _link_target(request, project, None)
    return _file_response(request, project, file_id, name)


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
    ping = body.target_indoor_ping
    area = AreaTarget(ping, body.title_ping, body.public_ratio_pct) if ping is not None else None
    wants_replay = area is not None or body.calibration is not None or body.units is not None

    calibration = None
    if body.calibration is not None:
        c = body.calibration
        if any(
            not (0 <= p.x <= project["image_width"] and 0 <= p.y <= project["image_height"])
            for p in (c.a, c.b)
        ):
            raise ApiError(422, "INVALID_CALIBRATION", "校正點超出底圖。")
        span = ((c.a.x - c.b.x) ** 2 + (c.a.y - c.b.y) ** 2) ** 0.5
        if span < 20:
            raise ApiError(422, "CALIBRATION_TOO_SHORT", "校正的兩點距離太近，請選擇較長的已知尺寸。")
        if max(project["image_width"], project["image_height"]) * c.length_mm > MAX_COORD * span:
            raise ApiError(422, "INVALID_CALIBRATION", "校正比例超出平面範圍。")
        calibration = Calibration(a=(c.a.x, c.a.y), b=(c.b.x, c.b.y), length_mm=c.length_mm)
    cached = replayed = False
    res = None
    charge = None
    crop = body.crop
    stored_crop = Crop.model_validate(stored["crop"]) if stored and stored.get("crop") else None
    if wants_replay and stored and (crop is None or crop == stored_crop):
        crop = stored_crop
        raw = RawExtraction.model_validate(stored["raw"])
        provider_name, model = stored["provider"], stored["model"]
        origin = tuple(stored["originPx"])
        replayed = True
        try:
            png = await run_in_threadpool(
                request.app.state.storage.get, project["id"], f"{project['image_id']}.png"
            )
        except FileNotFoundError:
            png = None
    else:
        await run_in_threadpool(request.app.state.limits.ai, request, project["id"], x_account_token)
        png = await run_in_threadpool(
            request.app.state.storage.get, project["id"], f"{project['image_id']}.png"
        )
        image = PreparedImage(
            png=png, width=project["image_width"], height=project["image_height"], sha256=sha
        )
        if crop:
            image = await run_in_threadpool(crop_image, image, crop)
        raw, cached, res = await _metered_raw(
            request, service, project, image, x_account_token, idempotency_key
        )
        provider_name, model = service.provider.name, service.provider.model
        local_raw = raw
        origin = tuple(stored["originPx"]) if stored and crop == stored_crop else None

    meter = request.app.state.meter
    try:
        if crop and not replayed:
            raw = translate(raw, crop.x, crop.y)
        current = PlanV1.model_validate_json(project["plan_json"])
        now = now_iso()
        result = await run_in_threadpool(
            lambda: postprocess(
                raw,
                png=png,
                crop=crop,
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
                area=area,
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
                "crop": crop.model_dump() if crop else None,
                "raw": raw.model_dump(mode="json"),
            }
            published = await run_in_threadpool(
                db.publish_extraction,
                project["id"],
                sha,
                json.dumps(record),
                f"{project['id']}:{service.cache_key(image.sha256)}",
                provider_name,
                model,
                local_raw.model_dump_json(),
                now,
                res.id if res else None,
            )
            if published is None:
                raise ApiError(409, "IMAGE_CHANGED", "底圖已更換或專案已刪除。")
            cached = published
    except (ValueError, ArithmeticError):
        meter.refund(res, "invalid_geometry")
        raise ApiError(422, "INVALID_GEOMETRY", "無法套用平面尺寸，請檢查比例與裁切範圍。") from None
    except BaseException:
        meter.refund(res, "failed")
        raise
    if res is not None:
        if cached:
            await run_in_threadpool(meter.refund, res, "cache_hit")
        status = "refunded" if cached else "committed"
        balance = await run_in_threadpool(meter.store.balance, res.account_id)
        charge = Charge(feature=res.feature, credits=res.credits, status=status, balance=balance)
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
) -> tuple[RawExtraction, bool, Reservation | None]:
    """Credits: reserve before the spend guard, refund on failure or cache hit, else commit."""
    meter = request.app.state.meter
    if not request.app.state.settings.extraction_enabled:
        raise ApiError(503, "EXTRACTION_DISABLED", "影像辨識暫停服務中，您仍可手動繪製與編輯平面。")
    account = await run_in_threadpool(meter.require_account, account_token)
    res = await run_in_threadpool(
        meter.reserve, account, "floorplan_extract", idempotency_key=idempotency_key, ref=project["id"]
    )
    if res is not None and res.existing:
        # A retry can read this project's cached pixels, never trigger another paid call
        # or settle a concurrent request's hold.
        if res.status == "held":
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "辨識進行中，請稍後再試。")
        raw, cached = await service.get_raw(project["id"], image, cache_only=True)
        return raw, cached, None
    try:
        raw, cached = await service.get_raw(project["id"], image)
    except BaseException:
        meter.refund(res, "failed")  # sync on purpose: must also run when cancelled
        raise
    request.app.state.audit.record(
        "ai.extract",
        request=request,
        project_id=project["id"],
        account_id=res.account_id if res else None,
        cached=cached,
    )
    return raw, cached, res

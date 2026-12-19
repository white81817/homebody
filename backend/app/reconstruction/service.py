"""Job bodies: call the provider, store assets, optionally run Blender, then
derive the plan draft (photos/video) or cross-check against the plan (floor plan).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from ..api.models import AssetInfo, JobResult, JobUsage
from ..errors import ApiError
from ..plan import schema as s
from ..plan.validate import output_issues
from ..vision.base import ProviderError
from .base import ProviderOutput, ReconstructionOutput, ReconstructionRequest
from .blender import blender_available, run_blender
from .crosscheck import cross_check, glb_extents
from .mock import DEMO_WARNING
from .to_plan import geometry_to_plan

if TYPE_CHECKING:
    from ..jobs import JobRunner

CONTENT_TYPES = {
    "glb": ("model/gltf-binary", "glb"),
    "blend": ("application/x-blender", "blend"),
    "blender_script": ("text/x-python", "py"),
    "geometry_json": ("application/json", "json"),
}


def _now() -> str:
    from ..jobs import now_iso

    return now_iso()


def _invalid() -> ProviderError:
    return ProviderError("RECONSTRUCTION_INVALID", "3D 重建結果無法使用，點數已退回，請更換照片後再試。")


class AssetWriter:
    def __init__(self, runner: JobRunner, project_id: str, job_id: str):
        self.runner, self.project_id, self.job_id = runner, project_id, job_id
        self.assets: list[AssetInfo] = []

    async def put(self, kind: str, data: bytes) -> AssetInfo:
        if len(data) > self.runner.settings.max_asset_bytes:
            raise ApiError(413, "ASSET_TOO_LARGE", "3D 模型檔案過大。")
        if not await run_in_threadpool(self.runner.db.project_exists, self.project_id):
            raise ApiError(410, "PROJECT_DELETED", "專案已刪除。")
        ctype, ext = CONTENT_TYPES[kind]
        asset_id = "ast_" + secrets.token_hex(16)
        await run_in_threadpool(self.runner.storage.put, self.project_id, f"{asset_id}.{ext}", data)
        if not await run_in_threadpool(self.runner.db.project_exists, self.project_id):
            # Deleted while we were writing: don't leave an orphan file behind.
            await run_in_threadpool(self.runner.storage.delete_project, self.project_id)
            raise ApiError(410, "PROJECT_DELETED", "專案已刪除。")
        await run_in_threadpool(
            self.runner.db.add_asset,
            {
                "id": asset_id,
                "project_id": self.project_id,
                "job_id": self.job_id,
                "kind": kind,
                "filename": f"{asset_id}.{ext}",
                "content_type": ctype,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "created_at": _now(),
            },
        )
        info = AssetInfo(
            id=asset_id,
            kind=kind,  # type: ignore[arg-type]
            content_type=ctype,
            size_bytes=len(data),
            url=f"/api/projects/{self.project_id}/assets/{asset_id}",
        )
        self.assets.append(info)
        return info


async def _call(runner: JobRunner, req: ReconstructionRequest) -> tuple[ReconstructionOutput, ProviderOutput]:
    out = await runner.provider.reconstruct(req, timeout_s=runner.settings.reconstruction_timeout_s)
    try:
        return ReconstructionOutput.model_validate(out.data), out
    except ValidationError as e:
        raise _invalid() from e


async def _store_outputs(
    runner: JobRunner, writer: AssetWriter, parsed: ReconstructionOutput
) -> tuple[bytes | None, str]:
    """Store geometry/script/GLB; run Blender when configured. Returns (best GLB, blender status)."""
    await writer.put(
        "geometry_json",
        json.dumps(parsed.geometry.model_dump(by_alias=True), ensure_ascii=False, indent=1).encode(),
    )
    glb: bytes | None = None
    if parsed.glb_base64:
        if len(parsed.glb_base64) > runner.settings.max_asset_bytes * 4 // 3 + 4:
            raise ApiError(413, "ASSET_TOO_LARGE", "3D 模型檔案過大。")
        try:
            candidate = base64.b64decode(parsed.glb_base64, validate=True)
        except (binascii.Error, ValueError):
            candidate = b""
        if candidate and await run_in_threadpool(glb_extents, candidate) is not None:
            glb = candidate
            await writer.put("glb", glb)
    blender = "none"
    if parsed.blender_script:
        await writer.put("blender_script", parsed.blender_script.encode())
        blender = "stored"
        st = runner.settings
        if st.blender_allowed and blender_available(st.blender_bin):
            result = await run_in_threadpool(
                run_blender,
                st.blender_bin,  # type: ignore[arg-type]
                parsed.blender_script,
                timeout_s=st.blender_timeout_s,
                max_output_bytes=st.max_asset_bytes,
                deny_network=st.blender_deny_network,
                deny_read=[st.data_dir],
            )
            if result.ok and result.glb and await run_in_threadpool(glb_extents, result.glb) is not None:
                blender = "executed"
                glb = result.glb  # the rendered script wins over a provider-supplied GLB
                await writer.put("glb", result.glb)
                if result.blend:
                    await writer.put("blend", result.blend)
            else:
                blender = "failed"
    return glb, blender


def _usage(out: ProviderOutput) -> JobUsage | None:
    return JobUsage(**out.usage) if out.usage else None


async def capture_job(
    runner: JobRunner,
    *,
    job_id: str,
    project_id: str,
    req: ReconstructionRequest,
) -> dict[str, Any]:
    parsed, out = await _call(runner, req)
    writer = AssetWriter(runner, project_id, job_id)
    _, blender = await _store_outputs(runner, writer, parsed)
    row = await run_in_threadpool(runner.db.get_project, project_id)
    if row is None:
        raise ApiError(410, "PROJECT_DELETED", "專案已刪除。")
    current = s.PlanV1.model_validate_json(row["plan_json"])
    geo = parsed.geometry
    info = s.ReconstructionInfo(
        job_id=job_id,
        input="video" if req.mode == "video" else "photos",
        provider=runner.provider.name,
        model=runner.provider.model[:100],
        at=_now(),
        frame_count=max(1, min(64, len(req.frames))),
        confidence=geo.overall_confidence,
        estimated_error_mm=round(geo.estimated_error_mm) if geo.estimated_error_mm is not None else None,
        scale_reference=geo.scale_reference,
        blender=blender,  # type: ignore[arg-type]
        assets=[s.AssetRef(id=a.id, kind=a.kind, size_bytes=a.size_bytes) for a in writer.assets],
    )
    demo = any(DEMO_WARNING in w for w in geo.warnings)
    try:
        plan = await run_in_threadpool(geometry_to_plan, geo, current, _now(), info, demo=demo)
    except (ValueError, ArithmeticError) as e:
        raise _invalid() from e
    assert plan.scan is not None
    result = JobResult(
        plan=plan,
        warnings=plan.scan.warnings,
        issues=output_issues(plan),
        confidence=geo.overall_confidence,
        estimated_error_mm=info.estimated_error_mm,
        assets=writer.assets,
        blender=blender,  # type: ignore[arg-type]
        usage=_usage(out),
    )
    return result.model_dump(by_alias=True, exclude_none=True)


async def model_job(
    runner: JobRunner,
    *,
    job_id: str,
    project_id: str,
    req: ReconstructionRequest,
    plan: s.PlanV1,
    plan_version: int | None,
) -> dict[str, Any]:
    parsed, out = await _call(runner, req)
    writer = AssetWriter(runner, project_id, job_id)
    glb, blender = await _store_outputs(runner, writer, parsed)
    st = runner.settings
    check = None
    if plan.walls:
        check = await run_in_threadpool(
            lambda: cross_check(
                plan,
                parsed.geometry,
                glb,
                tolerance_pct=st.model_crosscheck_tolerance_pct,
                tolerance_mm=st.model_crosscheck_tolerance_mm,
                plan_version=plan_version,
            )
        )
    notes = [
        s.PlanWarning(code="RECONSTRUCTION_NOTE", message=w[:500])
        for w in parsed.geometry.warnings
        if DEMO_WARNING not in w
    ]
    if any(DEMO_WARNING in w for w in parsed.geometry.warnings):
        notes.insert(0, s.PlanWarning(code="DEMO_RESULT", message=DEMO_WARNING))
    result = JobResult(
        warnings=[*notes, *(check.warnings if check else [])],
        confidence=parsed.geometry.overall_confidence,
        assets=writer.assets,
        blender=blender,  # type: ignore[arg-type]
        cross_check=check,
        usage=_usage(out),
    )
    return result.model_dump(by_alias=True, exclude_none=True)

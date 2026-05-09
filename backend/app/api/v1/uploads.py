"""
Upload endpoints:
  POST /uploads/presign   return a pre-signed PUT URL for direct S3 upload
"""
from __future__ import annotations

import mimetypes
import uuid
from pathlib import PurePosixPath
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.core.storage import storage
from app.models.user import User

router = APIRouter(prefix="/uploads", tags=["uploads"])


# ── Request / Response schemas (local – not worth a separate file) ─────────────

class PresignRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: Optional[str] = Field(
        default=None,
        description="MIME type; inferred from filename extension if omitted",
    )
    # Optional: prefix the S3 key with a specific folder
    folder: Optional[str] = Field(
        default=None,
        description="Logical folder prefix, e.g. 'models', 'textures', 'thumbnails'",
    )


class PresignResponse(BaseModel):
    upload_url: str
    key: str
    content_type: str
    expires_in: int


# ── Allowed content types ──────────────────────────────────────────────────────

_ALLOWED_MIME_TYPES = {
    # Images
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/svg+xml",
    # 3-D models
    "model/gltf-binary",          # .glb
    "model/gltf+json",            # .gltf
    "application/octet-stream",   # fallback for binary uploads
    # HDR / EXR environment maps
    "image/x-exr",
    "image/vnd.radiance",
}

_PRESIGN_EXPIRES = 3600  # 1 hour


def _infer_content_type(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename)
    if mime:
        return mime
    # Manual overrides for less-common types
    ext = PurePosixPath(filename).suffix.lower()
    _overrides = {
        ".glb": "model/gltf-binary",
        ".gltf": "model/gltf+json",
        ".hdr": "image/vnd.radiance",
        ".exr": "image/x-exr",
    }
    return _overrides.get(ext, "application/octet-stream")


def _build_key(folder: Optional[str], filename: str, user_id: uuid.UUID) -> str:
    """
    Construct a namespaced S3 key:
      uploads/<user_id>/<folder>/<uuid>_<filename>
    """
    safe_filename = PurePosixPath(filename).name  # strip any path traversal
    unique_prefix = uuid.uuid4().hex[:8]
    parts = ["uploads", str(user_id)]
    if folder:
        # Strip leading/trailing slashes and allow only safe chars
        safe_folder = folder.strip("/").replace("..", "")
        if safe_folder:
            parts.append(safe_folder)
    parts.append(f"{unique_prefix}_{safe_filename}")
    return "/".join(parts)


# ── Endpoint ───────────────────────────────────────────────────────────────────

@router.post(
    "/presign",
    response_model=PresignResponse,
    summary="Get a pre-signed PUT URL for direct browser-to-S3 upload",
)
async def presign_upload(
    body: PresignRequest,
    current_user: User = Depends(get_current_user),
) -> PresignResponse:
    content_type = body.content_type or _infer_content_type(body.filename)

    if content_type not in _ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Content-type '{content_type}' is not allowed for upload",
        )

    key = _build_key(body.folder, body.filename, current_user.id)
    upload_url = await storage.get_presigned_upload_url(
        key=key,
        content_type=content_type,
        expires=_PRESIGN_EXPIRES,
    )

    return PresignResponse(
        upload_url=upload_url,
        key=key,
        content_type=content_type,
        expires_in=_PRESIGN_EXPIRES,
    )

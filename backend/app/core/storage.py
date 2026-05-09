"""
S3 / MinIO storage wrapper.

All boto3 calls are synchronous; we wrap them with asyncio.get_event_loop
run_in_executor so they don't block the event loop.
"""
from __future__ import annotations

import asyncio
import logging
from functools import partial
from typing import Optional

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class StorageClient:
    """Thin async wrapper around the boto3 S3 client."""

    def __init__(self) -> None:
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY,
            aws_secret_access_key=settings.S3_SECRET_KEY,
            config=Config(signature_version="s3v4"),
        )

    # ── Internal helpers ───────────────────────────────────────────────────────

    async def _run(self, func, *args, **kwargs):
        """Run a synchronous boto3 call in the default thread-pool executor."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, partial(func, *args, **kwargs))

    # ── Bucket management ──────────────────────────────────────────────────────

    async def ensure_bucket_exists(self) -> None:
        """Create the configured bucket if it does not already exist, and set public-read policy."""
        import json
        bucket = settings.S3_BUCKET
        try:
            await self._run(self._client.head_bucket, Bucket=bucket)
            logger.debug("Bucket '%s' already exists.", bucket)
        except ClientError as exc:
            error_code = exc.response["Error"]["Code"]
            if error_code in ("404", "NoSuchBucket"):
                await self._run(
                    self._client.create_bucket,
                    Bucket=bucket,
                )
                logger.info("Created bucket '%s'.", bucket)
            else:
                raise

        # Set public-read policy so assets are accessible without auth
        public_policy = json.dumps({
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"AWS": "*"},
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{bucket}/*"],
            }],
        })
        try:
            await self._run(
                self._client.put_bucket_policy,
                Bucket=bucket,
                Policy=public_policy,
            )
        except ClientError as exc:
            logger.debug("Could not set bucket policy (may already be set): %s", exc)

    # ── Upload ─────────────────────────────────────────────────────────────────

    async def upload_file(
        self,
        file_bytes: bytes,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """
        Upload *file_bytes* to S3 at *key*.

        Returns the public URL of the uploaded object.
        """
        await self._run(
            self._client.put_object,
            Bucket=settings.S3_BUCKET,
            Key=key,
            Body=file_bytes,
            ContentType=content_type,
        )
        return settings.get_public_url(key)

    # ── Pre-signed URLs ────────────────────────────────────────────────────────

    async def get_presigned_upload_url(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        expires: int = 3600,
    ) -> str:
        """
        Generate a pre-signed PUT URL so the frontend can upload directly to S3.
        """
        url: str = await self._run(
            self._client.generate_presigned_url,
            "put_object",
            Params={
                "Bucket": settings.S3_BUCKET,
                "Key": key,
                "ContentType": content_type,
            },
            ExpiresIn=expires,
        )
        return url

    async def get_presigned_download_url(
        self,
        key: str,
        expires: int = 3600,
    ) -> str:
        """
        Generate a pre-signed GET URL for a private S3 object.
        """
        url: str = await self._run(
            self._client.generate_presigned_url,
            "get_object",
            Params={
                "Bucket": settings.S3_BUCKET,
                "Key": key,
            },
            ExpiresIn=expires,
        )
        return url

    # ── Delete ─────────────────────────────────────────────────────────────────

    async def delete_file(self, key: str) -> None:
        """Delete an object from S3 by key (silently ignores missing objects)."""
        try:
            await self._run(
                self._client.delete_object,
                Bucket=settings.S3_BUCKET,
                Key=key,
            )
        except ClientError as exc:
            error_code = exc.response["Error"]["Code"]
            if error_code != "NoSuchKey":
                raise

    # ── Convenience: check existence ───────────────────────────────────────────

    async def object_exists(self, key: str) -> bool:
        """Return True if the S3 object exists."""
        try:
            await self._run(
                self._client.head_object,
                Bucket=settings.S3_BUCKET,
                Key=key,
            )
            return True
        except ClientError:
            return False

    # ── Public URL (no signing) ────────────────────────────────────────────────

    def public_url(self, key: str) -> str:
        """Return the public (non-signed) URL for a key."""
        return settings.get_public_url(key)


# ── Module-level singleton ─────────────────────────────────────────────────────
storage = StorageClient()

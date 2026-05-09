"""
Tier-1 render worker: Puppeteer + Three.js

Flow:
  1. Fetch the RenderJob and its associated Project from PostgreSQL (sync session)
  2. Write the floor-plan JSON to a temp file
  3. Invoke the Node.js render script via subprocess:
       node render-worker/scripts/render.js <json_path> <output_png_path> [settings_json]
  4. Upload the output PNG to S3
  5. Mark the job as done (or failed) in the DB

Celery runs synchronously, so we use SQLAlchemy's *sync* engine (psycopg2)
rather than the async asyncpg engine used by FastAPI.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from celery import Task
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models.render_job import RenderJob, RenderStatus
from app.models.project import Project
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Sync SQLAlchemy engine for use inside Celery tasks ─────────────────────────
_sync_engine = create_engine(
    settings.SYNC_DATABASE_URL,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
)
_SyncSession = sessionmaker(bind=_sync_engine, expire_on_commit=False)


def _get_sync_session() -> Session:
    return _SyncSession()


# ── Helpers ────────────────────────────────────────────────────────────────────

def _mark_failed(session: Session, job: RenderJob, message: str) -> None:
    """Update job status to failed and record the error message."""
    job.status = RenderStatus.failed
    job.error_message = message[:4000]  # avoid DB overflow
    job.completed_at = datetime.now(tz=timezone.utc)
    session.commit()
    logger.error("Render job %s FAILED: %s", job.id, message)


def _mark_done(session: Session, job: RenderJob, output_url: str) -> None:
    """Update job status to done and store the output URL."""
    job.status = RenderStatus.done
    job.output_url = output_url
    job.completed_at = datetime.now(tz=timezone.utc)
    session.commit()
    logger.info("Render job %s DONE: %s", job.id, output_url)


def _mark_processing(session: Session, job: RenderJob) -> None:
    job.status = RenderStatus.processing
    session.commit()


def _upload_png(png_path: str, job_id: uuid.UUID) -> str:
    """
    Upload the rendered PNG to S3 synchronously (boto3 is sync-native).
    Returns the public URL.
    """
    import boto3  # noqa: PLC0415
    from botocore.config import Config  # noqa: PLC0415

    client = boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        config=Config(signature_version="s3v4"),
    )
    key = f"renders/{job_id}/output.png"
    with open(png_path, "rb") as fh:
        client.put_object(
            Bucket=settings.S3_BUCKET,
            Key=key,
            Body=fh,
            ContentType="image/png",
        )
    return settings.get_public_url(key)


def _resolve_render_script() -> str:
    """
    Locate the Node.js render script.
    Looks in:
      1. RENDER_WORKER_SCRIPT env var (absolute path)
      2. <repo-root>/render-worker/scripts/render.js (relative to this file)
    """
    env_override = os.environ.get("RENDER_WORKER_SCRIPT")
    if env_override and Path(env_override).exists():
        return env_override

    # Walk up from this file to find render-worker/scripts/render.js
    here = Path(__file__).resolve()
    # Expected layout: backend/app/workers/render_tier1.py
    #                  backend/render-worker/scripts/render.js
    candidate = here.parents[2] / "render-worker" / "scripts" / "render.js"
    if candidate.exists():
        return str(candidate)

    raise FileNotFoundError(
        f"Could not find render.js. "
        f"Tried: {candidate}. "
        f"Set RENDER_WORKER_SCRIPT env var to override."
    )


# ── Celery task ────────────────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.render_tier1.render_tier1_task",
    bind=True,
    max_retries=2,
    default_retry_delay=10,
    acks_late=True,
    queue="render_tier1",
)
def render_tier1_task(self: Task, job_id: str) -> dict:
    """
    Tier-1 render task: invoke Puppeteer/Three.js to produce a PNG from the
    project's floor-plan JSON.

    Args:
        job_id: String UUID of the RenderJob row.

    Returns:
        dict with keys ``status`` and ``output_url`` on success.
    """
    logger.info("render_tier1_task started: job_id=%s", job_id)

    session = _get_sync_session()
    try:
        # ── 1. Fetch job ───────────────────────────────────────────────────────
        job: Optional[RenderJob] = session.get(RenderJob, uuid.UUID(job_id))
        if job is None:
            logger.error("RenderJob %s not found in DB; aborting.", job_id)
            return {"status": "error", "detail": "job not found"}

        if job.status not in (RenderStatus.queued, RenderStatus.processing):
            logger.warning(
                "RenderJob %s is already in status=%s; skipping.", job_id, job.status
            )
            return {"status": str(job.status)}

        _mark_processing(session, job)

        # ── 2. Fetch project ───────────────────────────────────────────────────
        project: Optional[Project] = session.get(Project, job.project_id)
        if project is None:
            _mark_failed(session, job, f"Project {job.project_id} not found")
            return {"status": "failed"}

        floor_plan = project.floor_plan or {}

        # ── 3. Build render payload ────────────────────────────────────────────
        render_payload = {
            "floorPlan": floor_plan,
            "settings": job.settings,
        }

        # ── 4. Write temp files ────────────────────────────────────────────────
        with tempfile.TemporaryDirectory(prefix="homebody_render_") as tmpdir:
            json_path = os.path.join(tmpdir, "scene.json")
            output_path = os.path.join(tmpdir, "output.png")

            with open(json_path, "w", encoding="utf-8") as fp:
                json.dump(render_payload, fp)

            # ── 5. Invoke the Node.js render script ────────────────────────────
            try:
                script_path = _resolve_render_script()
            except FileNotFoundError as exc:
                _mark_failed(session, job, str(exc))
                return {"status": "failed"}

            node_cmd = [
                "node",
                script_path,
                json_path,
                output_path,
            ]
            logger.debug("Running: %s", " ".join(node_cmd))

            timeout_seconds = int(os.environ.get("RENDER_TIMEOUT_SECONDS", "120"))
            try:
                proc = subprocess.run(
                    node_cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    env={
                        **os.environ,
                        "PUPPETEER_EXECUTABLE_PATH": os.environ.get(
                            "PUPPETEER_EXECUTABLE_PATH", "/usr/bin/chromium"
                        ),
                    },
                )
            except subprocess.TimeoutExpired:
                _mark_failed(session, job, f"Render script timed out after {timeout_seconds}s")
                return {"status": "failed"}

            if proc.returncode != 0:
                stderr = proc.stderr[-2000:] if proc.stderr else "(no stderr)"
                stdout = proc.stdout[-1000:] if proc.stdout else "(no stdout)"
                error_msg = f"render.js exited with code {proc.returncode}.\nstderr: {stderr}\nstdout: {stdout}"
                _mark_failed(session, job, error_msg)
                return {"status": "failed"}

            if not os.path.exists(output_path):
                _mark_failed(session, job, "render.js succeeded but output PNG was not created")
                return {"status": "failed"}

            # ── 6. Upload to S3 ────────────────────────────────────────────────
            try:
                output_url = _upload_png(output_path, job.id)
            except Exception as exc:  # noqa: BLE001
                _mark_failed(session, job, f"S3 upload failed: {exc}")
                return {"status": "failed"}

        # ── 7. Mark done ───────────────────────────────────────────────────────
        _mark_done(session, job, output_url)
        return {"status": "done", "output_url": output_url}

    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error in render_tier1_task: %s", exc)
        try:
            if job is not None:  # type: ignore[name-defined]
                _mark_failed(session, job, f"Unexpected error: {exc}")  # type: ignore[name-defined]
        except Exception:  # noqa: BLE001
            pass
        raise self.retry(exc=exc)

    finally:
        session.close()

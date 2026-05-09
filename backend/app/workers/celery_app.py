"""
Celery application factory.

Start a worker with:
  celery -A app.workers.celery_app worker --loglevel=info --queues=render_tier1,render_tier2
"""
from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "homebody",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.render_tier1",
        "app.workers.render_tier2",
    ],
)

# ── Configuration ──────────────────────────────────────────────────────────────
celery_app.conf.update(
    # Serialisation
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,

    # Routing: each tier gets its own queue for independent scaling
    task_routes={
        "app.workers.render_tier1.render_tier1_task": {"queue": "render_tier1"},
        "app.workers.render_tier2.render_tier2_task": {"queue": "render_tier2"},
    },

    # Result retention (24 h)
    result_expires=86400,

    # Retry / concurrency
    task_acks_late=True,
    worker_prefetch_multiplier=1,  # one task at a time per worker thread

    # Beat schedule (empty for now; add periodic cleanup tasks here)
    beat_schedule={},
)

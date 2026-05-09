"""
homebody – FastAPI application entry point
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import create_db_and_tables
from app.core.storage import storage

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle handler."""
    # ── Startup ────────────────────────────────────────────────────────────────
    logger.info("homebody API starting up …")

    # Ensure all SQLAlchemy tables exist (useful for dev; in prod use Alembic)
    await create_db_and_tables()

    # Make sure the S3/MinIO bucket exists
    try:
        await storage.ensure_bucket_exists()
        logger.info("S3 bucket '%s' is ready.", settings.S3_BUCKET)
    except Exception as exc:  # noqa: BLE001
        # Non-fatal: the app can still run without the bucket (uploads will fail)
        logger.warning("Could not verify S3 bucket: %s", exc)

    yield

    # ── Shutdown ───────────────────────────────────────────────────────────────
    logger.info("homebody API shutting down.")


def create_app() -> FastAPI:
    app = FastAPI(
        title="homebody API",
        description="Backend API for the homebody interior-design tool",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ── CORS ───────────────────────────────────────────────────────────────────
    allowed_origins = [
        "http://localhost:5173",       # Vite dev server
        "http://127.0.0.1:5173",
        settings.FRONTEND_URL,
    ]
    # Remove duplicates / empty strings
    allowed_origins = list({o for o in allowed_origins if o})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Trusted Hosts ──────────────────────────────────────────────────────────
    # Allow localhost variants for development; in production set ALLOWED_HOSTS env
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["*"],  # Tighten this in production via env config
    )

    # ── Routers ────────────────────────────────────────────────────────────────
    app.include_router(api_router)

    return app


app = create_app()

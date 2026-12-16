"""App factory. One process serves /api and (if built) the SPA from frontend/dist.

Run:  uvicorn app.asgi:app --reload   (from backend/)
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import errors
from .api.catalog import router as catalog_router
from .api.routes import RateLimiter, router
from .catalog import Catalog
from .config import Settings
from .db import Database
from .extraction import ExtractionService
from .storage import LocalStorage
from .vision.base import VisionProvider
from .vision.registry import get_provider

log = logging.getLogger(__name__)


class SPAStaticFiles(StaticFiles):
    """Serve index.html for unknown non-API paths so client routes survive reloads."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            if e.status_code == 404 and not path.startswith("api"):
                return await super().get_response("index.html", scope)
            raise


def create_app(
    settings: Settings | None = None,
    *,
    provider: VisionProvider | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Per-event-loop objects are created here (semaphores, HTTP client).
        async with httpx.AsyncClient(transport=http_transport) as client:
            p = provider or get_provider(settings, client)
            app.state.provider = p
            app.state.service = ExtractionService(settings, app.state.db, p)
            log.info("vision provider: %s (%s)", p.name, p.model)
            yield

    app = FastAPI(
        title="homebody",
        version="0.2.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.state.catalog = Catalog(app.state.db)
    app.state.catalog.seed()
    app.state.storage = LocalStorage(settings.data_dir / "images")
    app.state.create_limiter = RateLimiter(settings.create_projects_per_hour_per_ip, 3600)

    errors.install(app)

    @app.middleware("http")
    async def limit_json_body(request: Request, call_next):
        # Image and scan uploads stream with their own cap; everything else is small JSON.
        if not request.url.path.endswith(("/image", "/scan")):
            declared = request.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > settings.max_plan_bytes:
                return errors.error_response(request, 413, "BODY_TOO_LARGE", "資料過大。")
        return await call_next(request)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", "X-Edit-Token", "X-Access-Code"],
            expose_headers=["X-Request-Id", "Retry-After"],
        )

    app.include_router(router)
    app.include_router(catalog_router)

    if settings.frontend_dist.is_dir():
        app.mount("/", SPAStaticFiles(directory=settings.frontend_dist, html=True), name="spa")
    return app

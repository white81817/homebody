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
from .api.billing import router as billing_router
from .api.catalog import router as catalog_router
from .api.jobs import router as jobs_router
from .api.routes import RateLimiter, router
from .billing.ledger import CreditStore
from .billing.metering import Meter
from .billing.payments import PaymentProvider, get_payment_providers
from .billing.plans import load_config
from .catalog import Catalog
from .config import Settings
from .db import Database
from .extraction import ExtractionService
from .jobs import JobRunner
from .reconstruction.base import ReconstructionProvider
from .reconstruction.registry import get_reconstruction_provider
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
    reconstruction_provider: ReconstructionProvider | None = None,
    payment_providers: dict[str, PaymentProvider] | None = None,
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
            rp = reconstruction_provider or get_reconstruction_provider(settings, client)
            app.state.reconstruction_provider = rp
            runner = JobRunner(settings, app.state.db, app.state.storage, app.state.meter, rp)
            app.state.jobs = runner
            await runner.recover_interrupted()
            log.info("vision provider: %s (%s); reconstruction: %s (%s)", p.name, p.model, rp.name, rp.model)
            try:
                yield
            finally:
                await runner.shutdown()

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
    app.state.account_limiter = RateLimiter(settings.create_accounts_per_hour_per_ip, 3600)
    app.state.meter = Meter(settings, CreditStore(app.state.db), load_config(settings.entitlements_file))
    app.state.payments = (
        payment_providers if payment_providers is not None else get_payment_providers(settings)
    )

    errors.install(app)

    @app.middleware("http")
    async def limit_json_body(request: Request, call_next):
        # Image and scan uploads stream with their own cap; everything else is small JSON.
        if not request.url.path.endswith(("/image", "/scan", "/reconstructions")):
            declared = request.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > settings.max_plan_bytes:
                return errors.error_response(request, 413, "BODY_TOO_LARGE", "資料過大。")
        return await call_next(request)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=[
                "Content-Type",
                "X-Edit-Token",
                "X-Access-Code",
                "X-Account-Token",
                "Idempotency-Key",
            ],
            expose_headers=["X-Request-Id", "Retry-After"],
        )

    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(jobs_router)
    app.include_router(billing_router)

    if settings.frontend_dist.is_dir():
        app.mount("/", SPAStaticFiles(directory=settings.frontend_dist, html=True), name="spa")
    return app

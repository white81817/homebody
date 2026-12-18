"""App factory. One process serves /api and (if built) the SPA from frontend/dist.

Run:  uvicorn app.asgi:app --reload   (from backend/)
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import errors
from .api.autolayout import router as layout_router
from .api.billing import billing_return
from .api.billing import router as billing_router
from .api.catalog import router as catalog_router
from .api.jobs import router as jobs_router
from .api.photo3d import router as photo_router
from .api.planner import router as planner_router
from .api.routes import router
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
from .retention import purge
from .security import headers as security_headers
from .security import linux_sandbox
from .security.audit import AuditLog
from .security.bodylimit import BodyLimitMiddleware
from .security.crypto import EnvelopeCipher
from .security.ratelimit import Limits
from .security.signing import Keys
from .storage import LocalStorage
from .vision.base import VisionProvider
from .vision.layout import get_layout_provider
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
    linux_sandbox.configure(settings.linux_sandbox, settings.production)
    problems = settings.production_problems()
    if problems:
        raise RuntimeError("refusing to start: " + "; ".join(problems))

    async def retention_loop(app: FastAPI) -> None:
        interval = settings.retention_sweep_hours * 3600
        while True:
            try:
                await asyncio.to_thread(purge, app.state)
            except Exception:
                log.exception("retention sweep failed")
            await asyncio.sleep(interval)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Per-event-loop objects are created here (semaphores, HTTP client).
        async with httpx.AsyncClient(transport=http_transport) as client:
            p = provider or get_provider(settings, client)
            app.state.provider = p
            app.state.layout_provider = get_layout_provider(p, settings.astra_model)
            app.state.layout_slots = asyncio.Semaphore(settings.max_concurrent_extractions)
            app.state.service = ExtractionService(settings, app.state.db, p)
            rp = reconstruction_provider or get_reconstruction_provider(settings, client)
            app.state.reconstruction_provider = rp
            runner = JobRunner(settings, app.state.db, app.state.storage, app.state.meter, rp)
            app.state.jobs = runner
            await runner.recover_interrupted()
            if linux_sandbox.is_linux():
                log.info("linux tool sandbox: %s", linux_sandbox.status())
            log.info("vision provider: %s (%s); reconstruction: %s (%s)", p.name, p.model, rp.name, rp.model)
            sweeper = (
                asyncio.create_task(retention_loop(app), name="retention")
                if settings.retention_sweep_hours > 0
                else None
            )
            try:
                yield
            finally:
                if sweeper is not None:
                    sweeper.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await sweeper
                await runner.shutdown()

    app = FastAPI(
        title="homebody",
        version="0.2.0",
        lifespan=lifespan,
        docs_url=None if settings.production else "/api/docs",
        openapi_url=None if settings.production else "/api/openapi.json",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.state.catalog = Catalog(app.state.db)
    app.state.catalog.seed()
    app.state.storage = LocalStorage(settings.data_dir / "images", EnvelopeCipher.from_settings(settings))
    app.state.keys = Keys(settings)
    app.state.audit = AuditLog(app.state.db, app.state.keys)
    app.state.limits = Limits(settings)
    app.state.meter = Meter(settings, CreditStore(app.state.db), load_config(settings.entitlements_file))
    app.state.payments = (
        payment_providers if payment_providers is not None else get_payment_providers(settings)
    )

    errors.install(app)

    # The SPA is same-origin; in production plain-http origins (e.g. the dev default) are dropped.
    cors_origins = [o for o in settings.cors_origins if not settings.production or o.startswith("https://")]
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=[
                "Content-Type",
                "X-Edit-Token",
                "X-Access-Code",
                "X-Account-Token",
                "Idempotency-Key",
                "If-Match",
            ],
            expose_headers=["X-Request-Id", "Retry-After"],
        )
    # Outermost: every body (also chunked, without Content-Length) is capped before parsing.
    # Upload routes stream-check their own (smaller) caps first and answer UPLOAD_TOO_LARGE.
    app.add_middleware(
        BodyLimitMiddleware,
        default_limit=settings.max_plan_bytes,
        upload_limit=max(settings.max_upload_bytes, settings.recon_max_upload_bytes) + 1024 * 1024,
    )

    # Wrap early 413s and CORS preflight responses as well.
    app.add_middleware(security_headers.SecurityHeaders, hsts_max_age=settings.hsts_max_age)

    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(layout_router)
    app.include_router(planner_router)
    app.include_router(jobs_router)
    app.include_router(photo_router)
    app.include_router(billing_router)
    app.get("/billing/return")(billing_return)
    app.post("/billing/return")(billing_return)

    if settings.frontend_dist.is_dir():
        app.mount("/", SPAStaticFiles(directory=settings.frontend_dist, html=True), name="spa")
    return app

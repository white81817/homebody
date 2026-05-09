"""
Top-level v1 API router – aggregates all sub-routers under /api/v1.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, catalog, floorplan_ai, projects, renders, uploads

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(catalog.router)
api_router.include_router(renders.router)
api_router.include_router(uploads.router)
api_router.include_router(floorplan_ai.router)

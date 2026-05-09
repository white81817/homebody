"""
Tier-2 render worker: Blender GPU path-tracing

Design overview (not yet implemented):
  ─────────────────────────────────────────────────────────────────────────────
  When this task is invoked it should:

  1. Fetch the RenderJob and Project from PostgreSQL using the sync engine
     (same pattern as render_tier1.py).

  2. Convert the homebody floor-plan JSON into a Blender Python script or a
     .blend file:
       a. Generate walls, floors, and ceilings as mesh objects.
       b. Instantiate furniture GLB assets via bpy.ops.import_scene.gltf().
       c. Apply PBR materials (albedo, normal, roughness, metalness maps).
       d. Set up a HDRI environment light and area lights.
       e. Position the camera from job.settings["camera"].

  3. Invoke Blender headlessly:
       blender --background --python /tmp/homebody_render_<job_id>.py

     The Python script inside Blender sets the render output path and calls
       bpy.ops.render.render(write_still=True)
     with CYCLES engine and the sample count from job.settings["samples"].

  4. Upload the output EXR/PNG to S3 (same _upload_png helper from tier1).

  5. Mark the job done / failed in the DB.

  Environment requirements:
    - BLENDER_PATH env var pointing to the `blender` executable
    - Adequate GPU (CUDA / OptiX / Metal) drivers installed in the container
    - Sufficient /tmp space for intermediate .blend + texture cache
  ─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import logging

from celery import Task

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.workers.render_tier2.render_tier2_task",
    bind=True,
    max_retries=1,
    default_retry_delay=30,
    acks_late=True,
    queue="render_tier2",
)
def render_tier2_task(self: Task, job_id: str) -> dict:
    """
    Tier-2 GPU render via Blender Cycles.

    Args:
        job_id: String UUID of the RenderJob row.

    Returns:
        dict with keys ``status`` and ``output_url`` on success.

    Raises:
        NotImplementedError: Always, until the Blender integration is built.

    Implementation checklist (for whoever picks this up):
      [ ] Install Blender in the Docker image (or mount via host volume)
      [ ] Set BLENDER_PATH=/usr/bin/blender (or wherever it lives)
      [ ] Write a Jinja2 template for the Blender Python driver script
      [ ] Implement GLB asset downloading from S3 to a local cache dir
      [ ] Implement PBR material assignment in the driver script
      [ ] Add GPU device auto-detection (CUDA / OptiX / Metal / CPU fallback)
      [ ] Wire up _upload_png and _mark_done/_mark_failed from render_tier1
    """
    raise NotImplementedError(
        "Blender render not yet configured. "
        "Set BLENDER_PATH in .env and implement the Blender driver script. "
        "See the module docstring in app/workers/render_tier2.py for the full plan."
    )

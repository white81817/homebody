"""Async job runner for long AI work (photo/video → 3D, floor plan → 3D model).

Jobs are rows in the SQLite ``jobs`` table (queued → running → succeeded |
failed) executed as asyncio tasks in this process, bounded by
``MAX_CONCURRENT_RECONSTRUCTIONS`` and ``RECONSTRUCTION_TIMEOUT_S``.

Credits reserved at enqueue are committed on success and refunded on any
failure, timeout or interruption. Inputs live only in memory, so jobs that were
queued or running when the process stopped are marked ``INTERRUPTED`` (and
refunded) at the next startup — the user simply resubmits.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import threading
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.concurrency import run_in_threadpool

from .billing.metering import Meter
from .config import Settings
from .db import Database
from .errors import ApiError
from .reconstruction.base import ReconstructionProvider
from .storage import LocalStorage
from .vision.base import ProviderError

log = logging.getLogger(__name__)

Work = Callable[[], Awaitable[dict[str, Any]]]


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class JobRunner:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        storage: LocalStorage,
        meter: Meter,
        provider: ReconstructionProvider,
    ):
        self.settings = settings
        self.db = db
        self.storage = storage
        self.meter = meter
        self.provider = provider
        self.admission_lock = threading.Lock()
        self._sem = asyncio.Semaphore(settings.max_concurrent_reconstructions)
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._projects: dict[str, str] = {}

    def submit(
        self, job_id: str, reservation_id: str | None, work: Work, project_id: str | None = None
    ) -> None:
        task = asyncio.create_task(self._run(job_id, reservation_id, work), name=f"job-{job_id}")
        self._tasks[job_id] = task
        if project_id:
            self._projects[job_id] = project_id

        def done(_t, j=job_id):
            self._tasks.pop(j, None)
            self._projects.pop(j, None)

        task.add_done_callback(done)

    async def cancel_project(self, project_id: str) -> None:
        """Project deletion: stop its jobs (credits are refunded by the cancellation path)."""
        tasks = [
            self._tasks[j] for j, p in list(self._projects.items()) if p == project_id and j in self._tasks
        ]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def wait(self, job_id: str, timeout: float = 30.0) -> None:
        task = self._tasks.get(job_id)
        if task is not None:
            await asyncio.wait_for(asyncio.shield(task), timeout)

    async def _fail(self, job_id: str, rid: str | None, code: str, message: str) -> None:
        # Settle credits before publishing the terminal state, so pollers never see "failed" + "held".
        await run_in_threadpool(self.meter.refund_id, rid, code.lower())
        await run_in_threadpool(
            self.db.update_job,
            job_id,
            now_iso(),
            only_if=("queued", "running"),
            status="failed",
            error_code=code,
            error_message=message,
        )

    async def _run(self, job_id: str, rid: str | None, work: Work) -> None:
        try:
            async with self._sem:
                started = await run_in_threadpool(
                    self.db.update_job, job_id, now_iso(), only_if=("queued",), status="running"
                )
                if not started:
                    await run_in_threadpool(self.meter.refund_id, rid, "deleted")
                    return
                async with asyncio.timeout(self.settings.reconstruction_timeout_s):
                    result = await work()
                published = await run_in_threadpool(
                    self.db.complete_job, job_id, rid, json.dumps(result, ensure_ascii=False), now_iso()
                )
                if not published:
                    await run_in_threadpool(self.meter.refund_id, rid, "deleted")
        except (ApiError, ProviderError) as e:
            await self._fail(job_id, rid, e.code, e.message)
        except TimeoutError:
            await self._fail(job_id, rid, "RECONSTRUCTION_TIMEOUT", "3D 重建逾時，點數已退回，請稍後再試。")
        except asyncio.CancelledError:
            self.meter.refund_id(rid, "interrupted")
            self.db.update_job(
                job_id,
                now_iso(),
                only_if=("queued", "running"),
                status="failed",
                error_code="INTERRUPTED",
                error_message="伺服器重新啟動，工作已中斷，點數已退回，請重新送出。",
            )
            raise
        except Exception as exc:
            log.error("job %s failed (%s)", job_id, type(exc).__name__)
            await self._fail(job_id, rid, "INTERNAL", "3D 重建發生錯誤，點數已退回，請稍後再試。")

    async def recover_interrupted(self) -> None:
        for job in await run_in_threadpool(self.db.active_jobs):
            if job["id"] in self._tasks:
                continue
            await self._fail(
                job["id"],
                job["reservation_id"],
                "INTERRUPTED",
                "伺服器重新啟動，工作已中斷，點數已退回，請重新送出。",
            )

        # Startup is exclusive. A crash during extraction or between hold and
        # job insert can leave reservations with no job row at all.
        await run_in_threadpool(self.meter.store.refund_orphan_holds)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

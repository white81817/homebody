"""Extraction service: cache, single-flight, spend reservation, concurrency,
deadline and one repair retry around a :class:`VisionProvider`.

Guarantees (review #10):
- Kill switch: ``EXTRACTION_ENABLED=false`` → no provider calls at all.
- Cache hits are free; identical concurrent requests share one provider call.
- Every provider call (including the repair) reserves a unit in persistent
  SQLite counters *before* dispatch: per project and global per UTC day.
- At most ``MAX_CONCURRENT_EXTRACTIONS`` calls in flight; waiting is bounded.
- One end-to-end deadline covers queueing, provider calls and validation.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .config import Settings
from .db import Database
from .errors import ApiError
from .images import PreparedImage
from .vision.base import PROMPT_VERSION, VisionProvider
from .vision.raw import RawExtraction, bounds_errors

log = logging.getLogger(__name__)


def utc_day() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")


def seconds_to_utc_midnight() -> int:
    now = dt.datetime.now(dt.UTC)
    tomorrow = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


class ExtractionService:
    def __init__(self, settings: Settings, db: Database, provider: VisionProvider):
        self.settings = settings
        self.db = db
        self.provider = provider
        self._sem = asyncio.Semaphore(settings.max_concurrent_extractions)
        self._inflight: dict[str, asyncio.Task[RawExtraction]] = {}
        self.provider_calls = 0

    def cache_key(self, sha: str) -> str:
        return f"{sha}:{self.provider.name}:{self.provider.model}:{PROMPT_VERSION}"

    async def get_raw(self, project_id: str, image: PreparedImage) -> tuple[RawExtraction, bool]:
        if not self.settings.extraction_enabled:
            raise ApiError(503, "EXTRACTION_DISABLED", "影像辨識暫停服務中，您仍可手動繪製與編輯平面。")
        key = self.cache_key(image.sha256)
        cached = await run_in_threadpool(self.db.cache_get, key)
        if cached is not None:
            return RawExtraction.model_validate_json(cached), True
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.create_task(self._run(project_id, image, key))
            self._inflight[key] = task

            def _done(t: asyncio.Task, key: str = key) -> None:
                self._inflight.pop(key, None)
                if not t.cancelled():
                    t.exception()  # mark retrieved; waiters re-raise it themselves

            task.add_done_callback(_done)
        return await asyncio.shield(task), False

    async def _reserve(self, project_id: str) -> None:
        exhausted = await run_in_threadpool(
            self.db.reserve_extraction,
            project_id,
            utc_day(),
            self.settings.project_extraction_limit,
            self.settings.daily_extraction_limit,
        )
        if exhausted == "project":
            raise ApiError(429, "PROJECT_QUOTA", "此專案的自動辨識次數已達上限，請手動調整平面。")
        if exhausted == "day":
            raise ApiError(
                429,
                "DAILY_QUOTA",
                "今日自動辨識額度已用完，請明天再試或先手動繪製。",
                retry_after=seconds_to_utc_midnight(),
            )

    async def _run(self, project_id: str, image: PreparedImage, key: str) -> RawExtraction:
        s = self.settings
        loop = asyncio.get_running_loop()
        deadline = loop.time() + s.extraction_timeout_s

        def remaining() -> float:
            return deadline - loop.time()

        try:
            async with asyncio.timeout(s.extraction_timeout_s):
                try:
                    await asyncio.wait_for(self._sem.acquire(), timeout=min(s.queue_wait_s, remaining()))
                except TimeoutError:
                    raise ApiError(503, "BUSY", "目前辨識需求較多，請稍後再試。", retry_after=30) from None
                try:
                    hint: str | None = None
                    for attempt in range(2):
                        await self._reserve(project_id)
                        self.provider_calls += 1
                        data = await self.provider.extract(
                            image, timeout_s=max(1.0, remaining()), repair_hint=hint
                        )
                        errors: list[str]
                        try:
                            raw = RawExtraction.model_validate(data)
                            errors = bounds_errors(raw, image.width, image.height)
                        except ValidationError as e:
                            errors = [
                                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                                for err in e.errors()[:20]
                            ]
                        if not errors:
                            await run_in_threadpool(
                                self.db.cache_put,
                                key,
                                project_id,
                                self.provider.name,
                                self.provider.model,
                                raw.model_dump_json(),
                                dt.datetime.now(dt.UTC).isoformat(),
                            )
                            return raw
                        log.info(
                            "extraction attempt %d failed validation (%d errors)", attempt + 1, len(errors)
                        )
                        if attempt == 0 and remaining() >= s.min_repair_budget_s:
                            hint = "\n".join(errors)
                            continue
                        break
                    raise ApiError(
                        502,
                        "EXTRACTION_INVALID",
                        "無法從這張圖片辨識出有效的平面，請裁切成單一戶型後再試，或手動繪製。",
                    )
                finally:
                    self._sem.release()
        except TimeoutError:
            raise ApiError(504, "EXTRACTION_TIMEOUT", "影像辨識逾時，請稍後再試或手動繪製。") from None

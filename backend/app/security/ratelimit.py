"""In-memory sliding-window rate limits (one API process, see BACKEND_3D_BILLING.md).

Keys are namespaced (``ip:…``, ``project:…``, ``account:…``). Idle keys are
pruned so many distinct clients cannot grow memory without bound. Behind a
reverse proxy run uvicorn with ``--proxy-headers --forwarded-allow-ips=<proxy>``
so ``request.client.host`` is the real client address.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from ..errors import ApiError

MAX_KEYS = 100_000


class RateLimiter:
    def __init__(self, limit: int, window_s: float):
        self._lock = threading.Lock()
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque[float]] = {}
        self._last_prune = time.monotonic()

    def _prune(self, now: float) -> None:
        if now - self._last_prune < min(self.window, 60):
            return
        self._last_prune = now
        for key in [k for k, q in self.hits.items() if not q or now - q[-1] > self.window]:
            del self.hits[key]

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.limit <= 0:
            return True  # 0 disables the limit
        with self._lock:
            return self._allow(key, time.monotonic() if now is None else now)

    def _allow(self, key: str, now: float) -> bool:
        self._prune(now)
        if key not in self.hits and len(self.hits) >= MAX_KEYS:
            return False
        q = self.hits.setdefault(key, deque())
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class Limits:
    """Per-IP and per-project/account limits for uploads and AI endpoints."""

    def __init__(self, settings):
        s = settings
        self.checkout = RateLimiter(30, 3600)
        self.invite = RateLimiter(60, 3600)
        self.create_project = RateLimiter(s.create_projects_per_hour_per_ip, 3600)
        self.create_account = RateLimiter(s.create_accounts_per_hour_per_ip, 3600)
        self.upload_ip = RateLimiter(s.upload_rate_per_hour_per_ip, 3600)
        self.upload_project = RateLimiter(s.upload_rate_per_hour_per_project, 3600)
        self.ai_ip = RateLimiter(s.ai_rate_per_hour_per_ip, 3600)
        self.ai_project = RateLimiter(s.ai_rate_per_hour_per_project, 3600)
        self.ai_account = RateLimiter(s.ai_rate_per_hour_per_account, 3600)

    @staticmethod
    def _deny(message: str) -> ApiError:
        return ApiError(429, "RATE_LIMITED", message, retry_after=600)

    def upload(self, request: Request, project_id: str) -> None:
        if not self.upload_ip.allow("ip:" + client_ip(request)) or not self.upload_project.allow(
            "project:" + project_id
        ):
            raise self._deny("上傳過於頻繁，請稍後再試。")

    def ai(self, request: Request, project_id: str, account_token: str | None) -> None:
        """Charge only authenticated wallets' buckets. Called in the worker pool."""
        account = request.app.state.meter.require_account(account_token)
        account_id = account["id"] if account else None
        if (
            not self.ai_ip.allow("ip:" + client_ip(request))
            or not self.ai_project.allow("project:" + project_id)
            or (account_id and not self.ai_account.allow("account:" + account_id))
        ):
            raise self._deny("AI 功能使用過於頻繁，請稍後再試。")

"""In-memory sliding-window rate limits (one API process, see BACKEND_3D_BILLING.md).

Keys are namespaced (``ip:…``, ``project:…``, ``account:…``). Idle keys are
pruned so many distinct clients cannot grow memory without bound. Behind a
reverse proxy run uvicorn with ``--proxy-headers --forwarded-allow-ips=<proxy>``
so ``request.client.host`` is the real client address.
"""

from __future__ import annotations

import time
from collections import deque

from fastapi import Request

from ..errors import ApiError

MAX_KEYS = 100_000


class RateLimiter:
    def __init__(self, limit: int, window_s: float):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque[float]] = {}
        self._last_prune = time.monotonic()

    def _prune(self, now: float) -> None:
        if now - self._last_prune < self.window and len(self.hits) < MAX_KEYS:
            return
        self._last_prune = now
        for key in [k for k, q in self.hits.items() if not q or now - q[-1] > self.window]:
            del self.hits[key]

    def allow(self, key: str, now: float | None = None) -> bool:
        if self.limit <= 0:
            return True  # 0 disables the limit
        now = time.monotonic() if now is None else now
        self._prune(now)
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
        """Checked before any credit reservation or provider call.

        The account key is the token's account id prefix (``acct_…``); an invalid
        token still consumes the slot, and is rejected later by the meter.
        """
        account_id = (account_token or "").partition(".")[0][:60]
        if (
            not self.ai_ip.allow("ip:" + client_ip(request))
            or not self.ai_project.allow("project:" + project_id)
            or (account_id and not self.ai_account.allow("account:" + account_id))
        ):
            raise self._deny("AI 功能使用過於頻繁，請稍後再試。")

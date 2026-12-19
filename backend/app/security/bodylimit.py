"""Request body cap for every route, including chunked bodies without
``Content-Length`` (uvicorn itself has no body limit). Upload routes get their
own larger cap here and additionally stream-check it in the handler."""

from __future__ import annotations

import json
import uuid

from starlette.exceptions import HTTPException

UPLOAD_SUFFIXES = ("/image", "/scan", "/reconstructions")


class BodyTooLarge(HTTPException):
    """Raised from ``receive``; FastAPI re-raises HTTPExceptions from body parsing → 413 envelope."""

    def __init__(self) -> None:
        super().__init__(413)


class BodyLimitMiddleware:
    def __init__(self, app, *, default_limit: int, upload_limit: int):
        self.app = app
        self.default_limit, self.upload_limit = default_limit, upload_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        upload = scope["path"].endswith(UPLOAD_SUFFIXES)
        limit = self.upload_limit if upload else self.default_limit
        if scope["path"].startswith("/api/payments/webhook/"):
            limit = min(limit, 64 * 1024)
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and (not declared.isdigit() or len(declared) > 20 or int(declared) > limit):
            if len(declared) <= 20 and declared.isdigit() and upload:
                return await self.app(scope, receive, send)  # handler answers with its own 413 code
            return await _reject(send)
        seen = 0
        exceeded = started = replaced = False

        async def limited_receive():
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    raise BodyTooLarge()
            return message

        async def guarded_send(message):
            # FastAPI turns an exception raised while reading the body into its own 400: once the
            # cap was hit, whatever the app answers is replaced by the 413 envelope.
            nonlocal started, replaced
            if replaced:
                return
            if message["type"] == "http.response.start":
                if exceeded:
                    replaced = True
                    return await _reject(send)
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except BodyTooLarge:
            if not started and not replaced:
                await _reject(send)


async def _reject(send) -> None:
    body = json.dumps(
        {"error": {"code": "BODY_TOO_LARGE", "message": "資料過大。", "requestId": uuid.uuid4().hex}},
        ensure_ascii=False,
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})

"""Safe error responses: ``{"error": {"code", "message" (zh-TW), "requestId"}}``."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .images import ImageRejected
from .vision.base import ProviderError

log = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retry_after: int | None = None,
        extra: dict | None = None,
    ):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.extra = extra or {}


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid.uuid4().hex


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    *,
    retry_after: int | None = None,
    extra: dict | None = None,
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "requestId": _rid(request), **(extra or {})}}
    headers = {"Cache-Control": "no-store"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(body, status_code=status, headers=headers)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        try:
            response = await call_next(request)
        except Exception as exc:
            # Avoid server traceback logging of validation inputs, upstream text or local paths.
            log.error("unhandled %s (request %s)", type(exc).__name__, _rid(request))
            response = error_response(request, 500, "INTERNAL", "系統發生錯誤，請稍後再試。")
        response.headers["X-Request-Id"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError):
        return error_response(
            request, exc.status, exc.code, exc.message, retry_after=exc.retry_after, extra=exc.extra
        )

    @app.exception_handler(ProviderError)
    async def _provider(request: Request, exc: ProviderError):
        return error_response(request, exc.status, exc.code, exc.message, retry_after=exc.retry_after)

    @app.exception_handler(ImageRejected)
    async def _image(request: Request, exc: ImageRejected):
        status = 413 if exc.code == "IMAGE_TOO_LARGE" else 415 if exc.code == "UNSUPPORTED_TYPE" else 400
        return error_response(request, status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # Extra field names and validator messages can contain arbitrary request text.
        details = [{"type": e.get("type")} for e in exc.errors()[:50]]
        return error_response(
            request, 422, "VALIDATION_ERROR", "資料格式不正確。", extra={"details": details}
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 413: "BODY_TOO_LARGE"}.get(
            exc.status_code, "HTTP_ERROR"
        )
        msg = {404: "找不到資源。", 405: "不支援此操作。", 413: "資料過大。"}.get(
            exc.status_code, "請求錯誤。"
        )
        return error_response(request, exc.status_code, code, msg)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.error("unhandled %s (request %s)", type(exc).__name__, _rid(request))
        return error_response(request, 500, "INTERNAL", "系統發生錯誤，請稍後再試。")

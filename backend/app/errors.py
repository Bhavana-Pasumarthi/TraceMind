"""Application errors and the single JSON error envelope the API returns.

Every error response has the same shape::

    {"error": {"code": "conflict", "message": "...", "request_id": "...", "details": [...]},
     "detail": "..."}

``detail`` repeats the message for clients written against FastAPI's default body.
"""

from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = structlog.get_logger()

STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    503: "unavailable",
    504: "timeout",
}


class AppError(Exception):
    """Expected, client-visible failure with a stable status and message."""

    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvestigationConflict(AppError):
    status_code = 409


class InvestigationTimeout(AppError):
    status_code = 504


def error_body(status: int, message: str, request: Request, details=None) -> dict:
    error = {
        "code": STATUS_CODES.get(status, "internal_error" if status >= 500 else "error"),
        "message": message,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details:
        error["details"] = details
    return {"error": error, "detail": message}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        return JSONResponse(error_body(exc.status_code, exc.message, request), exc.status_code)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return JSONResponse(
            error_body(exc.status_code, message, request),
            exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
            for item in exc.errors()
        ]
        return JSONResponse(
            error_body(422, "Request validation failed", request, details), 422
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        # Internals stay in the log; the client gets a generic message and the id.
        logger.error(
            "unhandled_exception",
            request_id=getattr(request.state, "request_id", None),
            error_type=type(exc).__name__,
            path=request.url.path,
        )
        return JSONResponse(error_body(500, "Internal server error", request), 500)

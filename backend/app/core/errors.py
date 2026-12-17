"""Every error leaves the API in the envelope from API_CONTRACT.md section 1."""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger("stallflow")

STATUS_CODES = {
    400: "MALFORMED_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    503: "DEPENDENCY_UNAVAILABLE",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def error_response(
    request: Request, status: int, code: str, message: str, details: dict | None = None
) -> JSONResponse:
    request_id = request.state.request_id
    body = {"code": code, "message": message, "details": details or {}, "request_id": request_id}
    return JSONResponse({"error": body}, status, headers={"X-Request-ID": request_id})


def install_error_handling(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        try:
            response = await call_next(request)
        except Exception as error:
            # Only the type is logged: messages can carry tokens or personal data.
            logger.error(
                "unhandled %s request_id=%s", type(error).__name__, request.state.request_id
            )
            return error_response(request, 500, "INTERNAL_ERROR", "Unexpected server error.")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        return error_response(request, error.status, error.code, error.message, error.details)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        code = STATUS_CODES.get(error.status_code, "ERROR")
        return error_response(request, error.status_code, code, str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        # Field paths and reasons only; submitted values are never echoed back.
        issues = [
            {"field": ".".join(str(part) for part in item["loc"]), "reason": item["msg"]}
            for item in error.errors()
        ]
        return error_response(
            request, 422, "VALIDATION_ERROR", "Request validation failed.", {"issues": issues}
        )

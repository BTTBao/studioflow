import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base domain exception mapped to a sanitized HTTP response."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "INTERNAL_SERVER_ERROR"
    message: str = "An unexpected error occurred."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.message
        super().__init__(self.message)


class AssetNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "ASSET_NOT_FOUND"
    message = "Rental asset was not found for the specified tenant."


class ReservationConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "RESERVATION_CONFLICT"
    message = "The requested time slot overlaps an existing active reservation."


class InvalidReservationRangeError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_RESERVATION_RANGE"
    message = "endsAt must be strictly greater than startsAt."


def extract_pg_sqlstate(exc: BaseException | None) -> str | None:
    """Extract PostgreSQL SQLSTATE from psycopg 3 or DBAPI exception objects."""
    if exc is None:
        return None
    sqlstate = getattr(exc, "sqlstate", None)
    if isinstance(sqlstate, str):
        return sqlstate
    pgcode = getattr(exc, "pgcode", None)
    if isinstance(pgcode, str):
        return pgcode
    return None


def _sanitize_validation_errors(errors: tuple[Any, ...] | list[Any]) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        if isinstance(err, dict):
            sanitized.append(
                {
                    "loc": list(err.get("loc", ())),
                    "msg": str(err.get("msg", "Invalid value")),
                    "type": str(err.get("type", "value_error")),
                }
            )
    return sanitized


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers that never leak DB internals or stack traces."""

    @app.exception_handler(AppError)
    def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": _sanitize_validation_errors(list(exc.errors())),
                }
            },
        )

    @app.exception_handler(Exception)
    def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while processing request", exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected internal error occurred.",
                }
            },
        )

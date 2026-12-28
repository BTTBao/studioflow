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


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "AUTHENTICATION_FAILED"
    message = "Authentication credentials are missing or invalid."


class InvalidCredentialsError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "INVALID_CREDENTIALS"
    message = "Invalid email or password."


class TokenRevokedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "TOKEN_REVOKED"
    message = "Token has been revoked."


class AccountDisabledError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "ACCOUNT_DISABLED"
    message = "User account is disabled."


class AuthorizationError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "FORBIDDEN"
    message = "You do not have permission to perform this action."


class CsrfValidationError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "CSRF_VALIDATION_FAILED"
    message = "CSRF or origin validation failed for cookie-authenticated request."


class AssetNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "ASSET_NOT_FOUND"
    message = "Rental asset was not found for the specified tenant."


class ReservationNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "RESERVATION_NOT_FOUND"
    message = "Rental reservation was not found for the specified tenant."


class ReservationConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "RESERVATION_CONFLICT"
    message = "The requested time slot overlaps an existing active reservation."


class AssetCodeConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "ASSET_CODE_CONFLICT"
    message = "A rental asset with this code already exists for this tenant."


class AssetInUseError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "ASSET_IN_USE"
    message = "Asset is referenced by rental history and cannot be deleted; retire it instead."


class ResourceNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "RESOURCE_NOT_FOUND"
    message = "Requested resource was not found for the specified tenant."


class ResourceConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "RESOURCE_CONFLICT"
    message = "A resource with the same unique identifier already exists for this tenant."


class OptimisticConcurrencyError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "STALE_VERSION"
    message = "The resource was modified by another request. Refresh and retry."


class OrderNotEditableError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "ORDER_NOT_EDITABLE"
    message = "Only draft rental orders can be edited."


class InvalidStateTransitionError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "INVALID_STATE_TRANSITION"
    message = "Requested state transition is not permitted."


class PolicyNotApprovedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFIRMATION_POLICY_NOT_APPROVED"
    message = (
        "Rental order confirmation is blocked until the deposit and confirmation "
        "business policy is formally approved."
    )


class AssetInCustodyError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "ASSET_IN_CUSTODY"
    message = "Physical asset is currently not in studio custody and cannot be handed over."


class AssetUnavailableError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "ASSET_UNAVAILABLE"
    message = "Physical asset has an active operational block or open blocking incident."


class IncidentAlreadyResolvedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "INCIDENT_ALREADY_RESOLVED"
    message = "This operational incident has already been resolved."


class CleaningBlockConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CLEANING_BLOCK_CONFLICT"
    message = "Overlapping active cleaning block already exists for this asset."


class LastOwnerProtectedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "LAST_OWNER_PROTECTED"
    message = "Cannot demote or disable the last active Owner of this studio."


class StaleQuoteError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "STALE_QUOTE"
    message = "Quote is stale because the draft order changed; recalculate a new quote."


class QuoteExpiredError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "QUOTE_EXPIRED"
    message = "Quote has expired; generate a fresh quote before acceptance."


class QuoteMismatchError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "QUOTE_MISMATCH"
    message = "Acceptance details do not match the current active quote."


class IdempotencyConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "IDEMPOTENCY_KEY_CONFLICT"
    message = "Idempotency key was already used with a different request payload."


class IdempotencyInProgressError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "IDEMPOTENCY_IN_PROGRESS"
    message = "An identical idempotent request is currently being processed. Retry shortly."


class LedgerUnbalancedError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "LEDGER_UNBALANCED"
    message = "Journal entry debits and credits must balance exactly in integer VND."


class LedgerImmutabilityError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "LEDGER_IMMUTABLE"
    message = "Posted financial ledger entries are append-only and cannot be modified or deleted."


class LedgerReversalError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "LEDGER_REVERSAL_REJECTED"
    message = "This financial journal entry cannot be reversed."


class FinanceSandboxBlockedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "FINANCE_WORKFLOW_DISABLED"
    message = (
        "Manual financial settlement workflows are disabled in this environment. "
        "Enable FINANCE_MANUAL_SETTLEMENT_SANDBOX_ENABLED only in isolated development/test."
    )


class FinancialObligationExceededError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "FINANCIAL_OBLIGATION_EXCEEDED"
    message = "Requested financial amount exceeds the permitted obligation or refundable limit."


class SelfApprovalNotAllowedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "SELF_APPROVAL_NOT_ALLOWED"
    message = (
        "Refund approval requires a distinct authorized approver different from the requester."
    )


class SettlementBlockedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "SETTLEMENT_BLOCKED"
    message = "Order cannot be marked settled while financial or operational obligations remain."


class InvalidImageUploadError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_IMAGE_FILE"
    message = "Uploaded file is not a supported, valid JPEG/PNG/WebP image within size limits."


class InvalidQueryParameterError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_QUERY_PARAMETER"
    message = "One or more query parameters are invalid."


class ImagePayloadTooLargeError(AppError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    code = "IMAGE_TOO_LARGE"
    message = "Uploaded image exceeds the maximum permitted byte size."


class PortalAccessDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "PORTAL_ACCESS_DENIED"
    message = "Album access link or session is invalid, expired, revoked, or not permitted."


class JourneyAccessDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "JOURNEY_ACCESS_DENIED"
    message = "Customer journey access link or session is invalid or not permitted."


class JourneyAccessExpiredError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "JOURNEY_ACCESS_EXPIRED"
    message = "Customer journey access link has expired."


class JourneyAccessRevokedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "JOURNEY_ACCESS_REVOKED"
    message = "Customer journey access link has been revoked."


class RateLimitExceededError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "RATE_LIMIT_EXCEEDED"
    message = "Too many requests. Please wait before retrying."


class StorageBackendError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "STORAGE_BACKEND_ERROR"
    message = "Photo object storage backend is currently unavailable or rejected credentials."


class ZipExportLimitExceededError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "ZIP_EXPORT_LIMIT_EXCEEDED"
    message = (
        "Requested ZIP export exceeds permitted limits. Select fewer photos and try again."
    )


class ZipExportConcurrencyError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "ZIP_EXPORT_BUSY"
    message = "Too many concurrent ZIP exports are in progress. Please retry shortly."


class StudioResourceConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "STUDIO_RESOURCE_CONFLICT"
    message = "One or more assigned studio resources already have an overlapping confirmed booking."


class StudioResourceUnavailableError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "STUDIO_RESOURCE_UNAVAILABLE"
    message = "One or more assigned studio resources are unavailable or inactive for this window."


class CoordinationBackendError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "COORDINATION_UNAVAILABLE"
    message = "Distributed coordination service is temporarily unavailable. Retry shortly."


class PackageVersionImmutableError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "PACKAGE_VERSION_IMMUTABLE"
    message = "Published studio service package versions are immutable and cannot be modified."


class ProductionDeliveryNotReadyError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "PRODUCTION_DELIVERY_NOT_READY"
    message = "Photo production job does not satisfy all delivery readiness requirements."


class InvalidReservationRangeError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_RESERVATION_RANGE"
    message = "endsAt must be strictly greater than startsAt."


class PublicStudioNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "PUBLIC_STUDIO_NOT_FOUND"
    message = "The requested studio website was not found."


class InvalidPublicSiteDataError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "INVALID_PUBLIC_SITE_DATA"
    message = "Public website content failed security or format validation."


class PublicSlugConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "PUBLIC_SLUG_CONFLICT"
    message = "This website slug is already in use by another studio."


class DuplicateInquiryError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "DUPLICATE_INQUIRY_SUBMISSION"
    message = (
        "A similar booking inquiry was already submitted recently. "
        "Please wait for the studio to contact you."
    )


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
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request.state.error_code = exc.code
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            if exc.code in ("AUTHENTICATION_FAILED", "INVALID_CREDENTIALS", "TOKEN_REVOKED"):
                metrics.inc("auth_denial_total", {"category": "authentication"})
            elif exc.code in ("FORBIDDEN", "ACCOUNT_DISABLED", "SELF_APPROVAL_NOT_ALLOWED"):
                metrics.inc("auth_denial_total", {"category": "authorization"})
            elif exc.code == "CSRF_VALIDATION_FAILED":
                metrics.inc("auth_denial_total", {"category": "csrf"})
            elif exc.code == "PORTAL_ACCESS_DENIED":
                metrics.inc("auth_denial_total", {"category": "portal_denied"})
            elif exc.code == "RATE_LIMIT_EXCEEDED":
                metrics.inc("portal_rate_limited_total")
            elif exc.code == "ZIP_EXPORT_LIMIT_EXCEEDED":
                metrics.inc("photo_zip_error_total", {"reason": "limit_exceeded"})
            elif exc.code == "ZIP_EXPORT_BUSY":
                metrics.inc("photo_zip_error_total", {"reason": "concurrency_busy"})
            elif exc.code in ("INVALID_IMAGE_FILE", "IMAGE_TOO_LARGE"):
                metrics.inc("photo_upload_total", {"outcome": "failure"})
                metrics.inc("photo_preview_failure_total")
        headers: dict[str, str] | None = None
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            headers = {"WWW-Authenticate": "Bearer"}
        return JSONResponse(
            status_code=exc.status_code,
            headers=headers,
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

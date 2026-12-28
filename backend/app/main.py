import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.core.config import Settings
from app.core.coordination import build_coordination_components
from app.core.errors import register_exception_handlers
from app.core.observability import StructuredLoggingMiddleware, StudioFlowMetricsRegistry
from app.db.session import create_db_engine, create_session_factory
from app.modules.analytics.router import router as analytics_router
from app.modules.catalog.router import router as catalog_router
from app.modules.customer_portal.router import (
    portal_router as customer_journey_portal_router,
)
from app.modules.customer_portal.router import (
    staff_router as customer_journey_staff_router,
)
from app.modules.finance.router import router as finance_router
from app.modules.identity.router import router as identity_router
from app.modules.notifications.adapters import NotificationAdapterRegistry
from app.modules.notifications.router import router as notifications_router
from app.modules.photo_delivery.portal_router import router as photo_portal_router
from app.modules.photo_delivery.router import router as photo_delivery_router
from app.modules.photo_delivery.storage import create_photo_storage
from app.modules.public_site.inquiry_router import (
    inquiry_manage_router,
    inquiry_public_router,
)
from app.modules.public_site.rental_inquiry_router import (
    rental_inquiry_manage_router,
    rental_inquiry_public_router,
)
from app.modules.public_site.router import (
    manage_router as public_site_manage_router,
)
from app.modules.public_site.router import (
    public_router as public_site_read_router,
)
from app.modules.rbac.router import router as rbac_router
from app.modules.rental.availability_router import router as availability_router
from app.modules.rental.custody_router import router as custody_router
from app.modules.rental.order_router import router as rental_order_router
from app.modules.rental.policy_router import router as rental_policy_router
from app.modules.rental.router import router as rental_router
from app.modules.rental.spike_router import spike_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.studio_services.router import (
    portal_delivery_router,
)
from app.modules.studio_services.router import (
    router as studio_services_router,
)
from app.modules.tenancy.router import router as tenancy_router

EXPECTED_ALEMBIC_HEAD = "20261228_0031"


def _probe_notification_outbox(app: FastAPI) -> dict[str, int | bool]:
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SET LOCAL statement_timeout = 2000"))
            pending = int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM notification_outbox_events "
                        "WHERE status IN ('pending', 'failed_retryable')"
                    )
                ).scalar_one()
            )
            dead_letter = int(
                conn.execute(
                    text(
                        "SELECT COUNT(*) FROM notification_outbox_events "
                        "WHERE status = 'dead_letter'"
                    )
                ).scalar_one()
            )
            return {
                "ok": True,
                "pendingBacklog": pending,
                "deadLetterCount": dead_letter,
            }
    except Exception:
        return {"ok": False, "pendingBacklog": -1, "deadLetterCount": -1}


def _probe_postgres_and_migrations(app: FastAPI) -> tuple[bool, bool, str | None]:
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SET LOCAL statement_timeout = 2000"))
            conn.execute(text("SELECT 1"))
            version = conn.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).scalar_one_or_none()
            version_str = str(version) if version else None
            return True, version_str == EXPECTED_ALEMBIC_HEAD, version_str
    except Exception:
        return False, False, None


def create_app(
    settings: Settings | None = None,
    *,
    include_phase0_spike_router: bool = False,
) -> FastAPI:
    """Application factory for the StudioFlow backend.

    The Phase 0 unauthenticated spike router is disabled by default and MUST only
    be enabled inside isolated concurrency tests.
    """
    resolved_settings = settings or Settings()
    engine = create_db_engine(resolved_settings)
    session_factory = create_session_factory(engine)
    metrics = StudioFlowMetricsRegistry()

    def _on_redis_error() -> None:
        metrics.inc("coordination_redis_error_total")

    redis_coord, rate_limiter, zip_limiter = build_coordination_components(
        resolved_settings,
        on_redis_error=_on_redis_error,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if redis_coord is not None:
                redis_coord.close()
            engine.dispose()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.2.0-phase1",
        debug=False,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.photo_storage = create_photo_storage(resolved_settings)
    app.state.notification_adapters = NotificationAdapterRegistry()
    app.state.redis_coordination = redis_coord
    app.state.portal_rate_limiter = rate_limiter
    app.state.zip_export_limiter = zip_limiter
    app.state.metrics = metrics

    app.add_middleware(StructuredLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Tenant-Id",
            "X-CSRF-Token",
            "X-Auth-Transport",
            "Idempotency-Key",
            "X-Request-Id",
            "X-Correlation-Id",
        ],
    )

    register_exception_handlers(app)
    app.include_router(identity_router)
    app.include_router(rbac_router)
    app.include_router(tenancy_router)
    app.include_router(catalog_router)
    app.include_router(rental_router)
    app.include_router(rental_order_router)
    app.include_router(custody_router)
    app.include_router(availability_router)
    app.include_router(rental_policy_router)
    app.include_router(finance_router)
    app.include_router(photo_delivery_router)
    app.include_router(photo_portal_router)
    app.include_router(scheduling_router)
    app.include_router(studio_services_router)
    app.include_router(portal_delivery_router)
    app.include_router(notifications_router)
    app.include_router(analytics_router)
    app.include_router(public_site_manage_router)
    app.include_router(public_site_read_router)
    app.include_router(inquiry_manage_router)
    app.include_router(inquiry_public_router)
    app.include_router(rental_inquiry_manage_router)
    app.include_router(rental_inquiry_public_router)
    app.include_router(customer_journey_staff_router)
    app.include_router(customer_journey_portal_router)
    if include_phase0_spike_router:
        app.include_router(spike_router)

    @app.get("/health", tags=["health"])
    @app.get("/livez", tags=["health"])
    def healthcheck() -> dict[str, str]:
        """Lightweight liveness probe (zero DB or object-storage calls)."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    def readiness_check(request: Request) -> Response:
        """Dependency readiness probe with bounded DB timeout, storage, and Redis checks."""
        pg_ok, mig_ok, mig_rev = _probe_postgres_and_migrations(request.app)
        storage = request.app.state.photo_storage
        storage_ok, storage_detail = storage.health_check()

        redis_coord_inst = getattr(request.app.state, "redis_coordination", None)
        redis_required = resolved_settings.redis_enabled
        if redis_coord_inst is not None:
            redis_ok, redis_detail = redis_coord_inst.health_check()
        else:
            redis_ok, redis_detail = (False, "redis_disabled_local_mode")

        notif_status = (
            _probe_notification_outbox(request.app)
            if (pg_ok and mig_ok)
            else {"ok": False, "pendingBacklog": -1, "deadLetterCount": -1}
        )

        is_ready = pg_ok and mig_ok and storage_ok and (redis_ok if redis_required else True)
        payload = {
            "status": "ready" if is_ready else "not_ready",
            "dependencies": {
                "postgres": {
                    "required": True,
                    "ok": pg_ok,
                    "migrationUpToDate": mig_ok,
                    "migrationRevision": mig_rev,
                    "expectedHead": EXPECTED_ALEMBIC_HEAD,
                },
                "photoStorage": {
                    "required": True,
                    "backend": storage.backend_name,
                    "ok": storage_ok,
                    "detail": storage_detail,
                },
                "redis": {
                    "required": redis_required,
                    "enabled": redis_required,
                    "ok": redis_ok,
                    "detail": redis_detail,
                },
                "notifications": {
                    "required": False,
                    "ok": bool(notif_status["ok"]),
                    "pendingBacklog": notif_status["pendingBacklog"],
                    "deadLetterCount": notif_status["deadLetterCount"],
                },
            },
            "optionalCloudServices": {
                "s3ObjectStorageConfigured": resolved_settings.photo_storage_backend == "s3",
                "redisCoordinationConfigured": redis_required,
            },
        }
        return JSONResponse(
            status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
        )

    @app.get("/metrics", tags=["observability"])
    def metrics_endpoint(request: Request) -> Response:
        expected_token = (
            resolved_settings.metrics_bearer_token.get_secret_value()
            if resolved_settings.metrics_bearer_token
            else None
        )
        if expected_token:
            auth_header = request.headers.get("authorization", "")
            provided = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            if not provided or not hmac.compare_digest(provided, expected_token):
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={
                        "error": {
                            "code": "UNAUTHORIZED",
                            "message": "Metrics access denied.",
                        }
                    },
                )

        pg_ok, mig_ok, _ = _probe_postgres_and_migrations(request.app)
        storage = request.app.state.photo_storage
        storage_ok, _ = storage.health_check()
        redis_coord_inst = getattr(request.app.state, "redis_coordination", None)
        redis_ok = redis_coord_inst.health_check()[0] if redis_coord_inst is not None else False
        zip_active = request.app.state.zip_export_limiter.active_lease_count()

        body = request.app.state.metrics.render_prometheus(
            postgres_up=pg_ok,
            migrations_up_to_date=mig_ok,
            storage_backend=storage.backend_name,
            storage_up=storage_ok,
            redis_enabled=resolved_settings.redis_enabled,
            redis_up=redis_ok,
            zip_lease_active=max(0, zip_active),
        )
        return PlainTextResponse(
            content=body,
            media_type="text/plain; version=0.0.4; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    return app


app = create_app()

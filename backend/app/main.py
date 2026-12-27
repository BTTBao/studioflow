from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text

from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.core.observability import StructuredLoggingMiddleware, StudioFlowMetricsRegistry
from app.db.session import create_db_engine, create_session_factory
from app.modules.catalog.router import router as catalog_router
from app.modules.finance.router import router as finance_router
from app.modules.identity.router import router as identity_router
from app.modules.photo_delivery.portal_router import router as photo_portal_router
from app.modules.photo_delivery.rate_limiter import SlidingWindowRateLimiter
from app.modules.photo_delivery.router import router as photo_delivery_router
from app.modules.photo_delivery.storage import create_photo_storage
from app.modules.photo_delivery.zip_exporter import ZipExportLimiter
from app.modules.rbac.router import router as rbac_router
from app.modules.rental.availability_router import router as availability_router
from app.modules.rental.custody_router import router as custody_router
from app.modules.rental.order_router import router as rental_order_router
from app.modules.rental.policy_router import router as rental_policy_router
from app.modules.rental.router import router as rental_router
from app.modules.rental.spike_router import spike_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.tenancy.router import router as tenancy_router

EXPECTED_ALEMBIC_HEAD = "20261227_0019"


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

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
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
    app.state.portal_rate_limiter = SlidingWindowRateLimiter(window_seconds=60.0)
    app.state.zip_export_limiter = ZipExportLimiter(
        resolved_settings.photo_zip_max_concurrent_jobs
    )
    app.state.metrics = StudioFlowMetricsRegistry()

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
    if include_phase0_spike_router:
        app.include_router(spike_router)

    @app.get("/health", tags=["health"])
    @app.get("/livez", tags=["health"])
    def healthcheck() -> dict[str, str]:
        """Lightweight liveness probe (zero DB or object-storage calls)."""
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    def readiness_check(request: Request) -> Response:
        """Dependency readiness probe with bounded DB timeout and storage verification."""
        pg_ok, mig_ok, mig_rev = _probe_postgres_and_migrations(request.app)
        storage = request.app.state.photo_storage
        storage_ok, storage_detail = storage.health_check()

        is_ready = pg_ok and mig_ok and storage_ok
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
            },
            "optionalCloudServices": {
                "s3ObjectStorageConfigured": resolved_settings.photo_storage_backend == "s3",
            },
        }
        return JSONResponse(
            status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
        )

    @app.get("/metrics", tags=["observability"])
    def metrics_endpoint(request: Request) -> PlainTextResponse:
        pg_ok, mig_ok, _ = _probe_postgres_and_migrations(request.app)
        storage = request.app.state.photo_storage
        storage_ok, _ = storage.health_check()
        body = request.app.state.metrics.render_prometheus(
            postgres_up=pg_ok,
            migrations_up_to_date=mig_ok,
            storage_backend=storage.backend_name,
            storage_up=storage_ok,
        )
        return PlainTextResponse(
            content=body,
            media_type="text/plain; version=0.0.4; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    return app


app = create_app()

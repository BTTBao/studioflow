from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings
from app.core.errors import register_exception_handlers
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
from app.modules.tenancy.router import router as tenancy_router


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
    if include_phase0_spike_router:
        app.include_router(spike_router)

    @app.get("/health", tags=["health"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

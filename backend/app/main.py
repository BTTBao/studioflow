from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings
from app.core.errors import register_exception_handlers
from app.db.session import create_db_engine, create_session_factory
from app.modules.identity.router import router as identity_router
from app.modules.rbac.router import router as rbac_router
from app.modules.rental.router import router as rental_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory for the StudioFlow Phase 0 backend spike."""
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
        version="0.1.0-phase0",
        debug=False,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    register_exception_handlers(app)
    app.include_router(identity_router)
    app.include_router(rbac_router)
    app.include_router(rental_router)

    @app.get("/health", tags=["health"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

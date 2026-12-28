import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.core.config import Settings, normalize_postgres_url
from app.db.session import create_db_engine, create_session_factory
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_INI_PATH = BACKEND_DIR / "alembic.ini"
ALEMBIC_SCRIPTS_DIR = BACKEND_DIR / "alembic"
TEST_JWT_SECRET = "studioflow-phase1-test-jwt-secret-key-at-least-32-bytes"


def build_alembic_config(database_url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI_PATH))
    cfg.set_main_option("script_location", str(ALEMBIC_SCRIPTS_DIR))
    cfg.attributes["database_url"] = normalize_postgres_url(database_url)
    return cfg


def run_alembic_upgrade(database_url: str, revision: str = "head") -> None:
    command.upgrade(build_alembic_config(database_url), revision)


def run_alembic_downgrade(database_url: str, revision: str = "base") -> None:
    command.downgrade(build_alembic_config(database_url), revision)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])


def _run_uvicorn_server(
    settings: Settings,
    *,
    include_phase0_spike_router: bool,
) -> Iterator[str]:
    port = _find_free_port()
    app = create_app(
        settings=settings,
        include_phase0_spike_router=include_phase0_spike_router,
    )
    config = uvicorn.Config(
        app=app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15.0
    ready = False
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{base_url}/health", timeout=1.0)
            if response.status_code == 200:
                ready = True
                break
        except httpx.HTTPError:
            time.sleep(0.05)

    if not ready:
        server.should_exit = True
        thread.join(timeout=5.0)
        raise RuntimeError("Failed to start local Uvicorn server for integration tests.")

    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer("postgres:16-alpine") as container:
        yield container


@pytest.fixture(scope="session")
def migrated_database_url(postgres_container: PostgresContainer) -> str:
    db_url = normalize_postgres_url(postgres_container.get_connection_url())
    run_alembic_upgrade(db_url)
    return db_url


@pytest.fixture(scope="session")
def test_settings(migrated_database_url: str) -> Settings:
    return Settings(
        DATABASE_URL=migrated_database_url,
        DB_POOL_SIZE=25,
        DB_MAX_OVERFLOW=10,
        DB_POOL_TIMEOUT=30,
        JWT_SECRET_KEY=SecretStr(TEST_JWT_SECRET),
        JWT_ISSUER="studioflow.test",
        JWT_AUDIENCE="studioflow.test.clients",
        ACCESS_TOKEN_TTL_SECONDS=300,
        REFRESH_TOKEN_TTL_SECONDS=3600,
    )


@pytest.fixture(scope="session")
def db_engine(test_settings: Settings) -> Iterator[Engine]:
    engine = create_db_engine(test_settings)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def live_server_url(test_settings: Settings) -> Iterator[str]:
    """Production app server (Phase 0 spike router is NOT mounted)."""
    yield from _run_uvicorn_server(test_settings, include_phase0_spike_router=False)


@pytest.fixture(scope="session")
def spike_server_url(test_settings: Settings) -> Iterator[str]:
    """Test-only app server mounting the Phase 0 concurrency spike router."""
    yield from _run_uvicorn_server(test_settings, include_phase0_spike_router=True)


@pytest.fixture
def clean_db(db_engine: Engine) -> Iterator[None]:
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE customer_journey_access_events, customer_journey_access_grants, "
                "public_rental_inquiry_items, public_rental_inquiries, "
                "public_costume_listings, public_booking_inquiries, public_service_listings, "
                "public_studio_profiles, public_portfolio_assets, "
                "notification_deliveries, notification_outbox_events, "
                "tenant_notification_preferences, notification_templates, "
                "photo_production_events, photo_production_tasks, "
                "photo_production_jobs, studio_service_idempotency_records, "
                "studio_service_booking_sessions, studio_service_bookings, "
                "studio_service_package_items, "
                "studio_service_package_versions, studio_service_packages, "
                "studio_resource_unavailability, "
                "studio_booking_resource_assignments, studio_bookings, "
                "studio_resources, studio_rooms, studio_locations, "
                "photo_asset_selections, photo_delivery_events, "
                "photo_album_access_tokens, photo_assets, photo_albums, "
                "financial_proposed_charges, financial_refund_requests, "
                "financial_manual_receipts, financial_idempotency_records, financial_reversals, "
                "financial_journal_lines, financial_journal_entries, financial_accounts, "
                "tenant_membership_audit_logs, tenant_membership_invites, "
                "tenant_brandings, tenant_memberships, refresh_sessions, users, "
                "rental_incident_affected_reservations, rental_incidents, "
                "asset_operational_blocks, asset_custody_events, "
                "asset_reservations, rental_command_idempotency, "
                "rental_quote_acceptances, rental_order_quotes, "
                "rental_order_items, rental_orders, "
                "rental_policy_versions, rental_policies, "
                "rental_assets, product_variants, rental_products, "
                "product_categories, customers, tenants RESTART IDENTITY;"
            )
        )
    yield


@pytest.fixture
def db_session_factory(
    db_engine: Engine,
    clean_db: None,
) -> sessionmaker[Session]:
    return create_session_factory(db_engine)


@pytest.fixture
def http_client(
    live_server_url: str,
    clean_db: None,
) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=live_server_url, timeout=15.0) as client:
        yield client


@pytest.fixture
def spike_http_client(
    spike_server_url: str,
    clean_db: None,
) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=spike_server_url, timeout=15.0) as client:
        yield client
